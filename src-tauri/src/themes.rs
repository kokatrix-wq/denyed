use crate::config::AppConfig;
use serde::Serialize;
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::fs::{self, DirEntry, File};
use std::io::{self, Read};
use std::path::Path;

const MAX_CSS_BYTES: u64 = 1024 * 1024;
const PLUGIN_PREFIX: &str = "plugins:";

#[derive(Debug, Serialize)]
pub struct ThemeInfo {
    pub id: String,
    pub name: String,
    pub author: String,
    pub version: String,
    pub description: String,
}

pub fn list(dir: &Path) -> Result<Vec<ThemeInfo>, String> {
    Ok(stylesheets(dir)?
        .into_iter()
        .filter_map(|(id, entry)| read_css(&entry).map(|css| metadata(id, &css)))
        .collect())
}

pub fn payload(dir: &Path, config: &AppConfig) -> Result<Value, String> {
    let quick_css = without_resources(&config.quick_css);
    if config.active_themes.is_empty() {
        return Ok(json!({ "themes": [], "quickCss": quick_css }));
    }

    let mut files = stylesheets(dir)?;
    let mut has_theme = false;
    let themes: Vec<Value> = config
        .active_themes
        .iter()
        .filter_map(|id| {
            let is_plugin = id.starts_with(PLUGIN_PREFIX);
            if !is_plugin && has_theme {
                return None;
            }
            let css = read_css(&files.remove(id)?)?;
            if !is_plugin {
                has_theme = true;
            }
            Some(json!({ "id": id, "css": without_resources(&css) }))
        })
        .collect();
    Ok(json!({
        "themes": themes,
        "quickCss": quick_css,
    }))
}

fn stylesheets(dir: &Path) -> Result<BTreeMap<String, DirEntry>, String> {
    let mut files = BTreeMap::new();
    add_stylesheets(dir, "", &mut files)?;
    if let Some(parent) = dir.parent() {
        add_stylesheets(&parent.join("plugins"), PLUGIN_PREFIX, &mut files)?;
    }
    Ok(files)
}

fn add_stylesheets(
    dir: &Path,
    prefix: &str,
    files: &mut BTreeMap<String, DirEntry>,
) -> Result<(), String> {
    let entries = match fs::read_dir(dir) {
        Ok(entries) => entries,
        Err(err) if err.kind() == io::ErrorKind::NotFound => return Ok(()),
        Err(err) => return Err(format!("Could not read {}: {err}", dir.display())),
    };
    for entry in entries {
        let entry = entry.map_err(|err| format!("Could not read {}: {err}", dir.display()))?;
        let name = entry.file_name();
        let Some(name) = name.to_str() else { continue };
        if !Path::new(name)
            .extension()
            .is_some_and(|ext| ext.eq_ignore_ascii_case("css"))
        {
            continue;
        }
        files.insert(format!("{prefix}{name}"), entry);
    }
    Ok(())
}

fn read_css(entry: &DirEntry) -> Option<String> {
    let path = entry.path();
    let metadata = fs::symlink_metadata(&path).ok()?;
    if !metadata.is_file() || metadata.len() > MAX_CSS_BYTES {
        return None;
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        // Skip all reparse points, including directory and file links.
        if metadata.file_attributes() & 0x400 != 0 {
            return None;
        }
    }
    let mut css = String::new();
    File::open(path)
        .ok()?
        .take(MAX_CSS_BYTES + 1)
        .read_to_string(&mut css)
        .ok()?;
    (css.len() as u64 <= MAX_CSS_BYTES).then_some(css)
}

fn metadata(id: String, css: &str) -> ThemeInfo {
    let name = id
        .strip_prefix(PLUGIN_PREFIX)
        .unwrap_or(&id)
        .rsplit_once('.')
        .map_or_else(|| id.clone(), |(stem, _)| stem.to_owned());
    let mut info = ThemeInfo {
        id,
        name,
        author: String::new(),
        version: String::new(),
        description: String::new(),
    };
    let Some((header, _)) = css
        .trim_start_matches('\u{feff}')
        .trim_start()
        .strip_prefix("/**")
        .and_then(|css| css.split_once("*/"))
    else {
        return info;
    };
    let header = header
        .lines()
        .map(|line| line.trim().trim_start_matches('*').trim())
        .collect::<Vec<_>>()
        .join("\n");
    let mut fields = header
        .match_indices('@')
        .filter(|(index, _)| *index == 0 || header[..*index].ends_with(char::is_whitespace))
        .filter(|(index, _)| {
            let key = header[*index + 1..].split_whitespace().next();
            matches!(
                key,
                Some(
                    "name"
                        | "author"
                        | "version"
                        | "description"
                        | "website"
                        | "source"
                        | "invite"
                        | "updateUrl"
                        | "donate"
                        | "patreon"
                        | "authorId"
                        | "authorLink"
                )
            )
        })
        .peekable();
    while let Some((start, _)) = fields.next() {
        let end = fields.peek().map_or(header.len(), |(index, _)| *index);
        let Some((key, value)) = header[start + 1..end].split_once(char::is_whitespace) else {
            continue;
        };
        let value = value.trim();
        if value.is_empty() {
            continue;
        }
        let field = match key {
            "name" => &mut info.name,
            "author" => &mut info.author,
            "version" => &mut info.version,
            "description" => &mut info.description,
            _ => continue,
        };
        *field = value.to_owned();
    }
    info
}

fn is_css_name_char(ch: char) -> bool {
    ch.is_ascii_alphanumeric() || matches!(ch, '-' | '_') || !ch.is_ascii()
}

// Keep selectors and declarations intact. Rename imports and resource functions
// to unknown CSS tokens, including identifiers spelled using CSS escapes.
fn without_resources(css: &str) -> String {
    let css = css
        .replace("\r\n", "\n")
        .replace(['\r', '\u{c}'], "\n")
        .replace('\0', "\u{fffd}");
    let mut chars = css.char_indices().peekable();
    let mut result = String::with_capacity(css.len());
    let mut copied = 0;
    let mut name = String::new();
    while let Some((start, ch)) = chars.next() {
        if ch == '/' && chars.next_if(|&(_, next)| next == '*').is_some() {
            while let Some((_, comment)) = chars.next() {
                if comment == '*' && chars.next_if(|&(_, next)| next == '/').is_some() {
                    break;
                }
            }
            continue;
        }
        if matches!(ch, '\'' | '"') {
            while let Some((_, inside)) = chars.next() {
                if inside == ch || inside == '\n' {
                    break;
                }
                if inside == '\\' {
                    chars.next();
                }
            }
            continue;
        }
        if !(ch == '@' || ch == '\\' || is_css_name_char(ch)) {
            continue;
        }

        name.clear();
        let mut next = ch;
        if ch == '@' {
            let Some((_, at_name)) =
                chars.next_if(|&(_, next)| next == '\\' || is_css_name_char(next))
            else {
                continue;
            };
            next = at_name;
        }
        loop {
            if next == '\\' {
                let Some((_, escaped)) = chars.next_if(|&(_, next)| next != '\n') else {
                    break;
                };
                if let Some(mut value) = escaped.to_digit(16) {
                    for _ in 1..6 {
                        let Some((_, digit)) = chars.next_if(|&(_, next)| next.is_ascii_hexdigit())
                        else {
                            break;
                        };
                        value = value * 16 + digit.to_digit(16).unwrap();
                    }
                    chars.next_if(|&(_, next)| matches!(next, ' ' | '\t' | '\n'));
                    name.push(
                        char::from_u32(value)
                            .filter(|&ch| ch != '\0')
                            .unwrap_or('\u{fffd}'),
                    );
                } else {
                    name.push(escaped);
                }
            } else {
                name.push(next);
            }
            let Some((_, part)) =
                chars.next_if(|&(_, next)| next == '\\' || is_css_name_char(next))
            else {
                break;
            };
            next = part;
        }

        name.make_ascii_lowercase();
        let replacement = if ch == '@' && name == "import" {
            Some("@denyed-blocked")
        } else if chars.peek().is_some_and(|&(_, next)| next == '(')
            && matches!(
                name.as_str(),
                "url" | "src" | "image" | "image-set" | "-webkit-image-set"
            )
        {
            Some("denyed-blocked")
        } else {
            None
        };
        if let Some(replacement) = replacement {
            result.push_str(&css[copied..start]);
            result.push_str(replacement);
            copied = chars.peek().map_or(css.len(), |&(index, _)| index);
        }
    }
    result.push_str(&css[copied..]);
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_standard_and_inline_metadata() {
        let theme = metadata(
            "night.theme.css".into(),
            "\u{feff}/** @name Night @author Neon\n * @version 1.2\n * @description Dark blue.\n * Local assets only.\n */\n:root {}",
        );
        assert_eq!(theme.name, "Night");
        assert_eq!(theme.author, "Neon");
        assert_eq!(theme.version, "1.2");
        assert_eq!(theme.description, "Dark blue.\nLocal assets only.");
        assert_eq!(
            metadata("plugins:plain.css".into(), "body {}").name,
            "plain"
        );
    }

    #[test]
    fn blocks_all_resource_locations_without_touching_comments_and_strings() {
        let css = r#"@\69 mport "https://example.test/a";
@IMPORT url(/a);
/* @import "preserved"; */
.a { content: "url(preserved)"; background: \75\72l(/b) }
.b { background: -webkit-IMAGE-SET("https://example.test/b" 1x) }
.c { background: image("https://example.test/c") }
.d { filter: URL(#local); color: blue; }
.e { --src: src("https://example.test/font"); }"#;
        let clean = without_resources(css);
        assert_eq!(clean.matches("@denyed-blocked").count(), 2);
        assert_eq!(clean.matches("denyed-blocked(").count(), 6);
        assert!(clean.contains(r#"/* @import "preserved"; */"#));
        assert!(clean.contains(r#"content: "url(preserved)""#));
        assert!(clean.contains("color: blue"));
        assert_eq!(without_resources(&clean), clean);
    }

    #[test]
    fn discovers_both_folders_and_only_loads_selected_files_in_order() {
        let base = tempfile::tempdir().unwrap();
        let dir = base.path().join("themes");
        let plugins = base.path().join("plugins");
        assert!(list(&dir).unwrap().is_empty());
        fs::create_dir(&dir).unwrap();
        fs::create_dir(&plugins).unwrap();
        fs::write(dir.join("a.css"), ".one { color: red }").unwrap();
        fs::write(dir.join("b.css"), ".extra { color: pink }").unwrap();
        fs::write(plugins.join("a.css"), ".two { color: blue }").unwrap();
        fs::write(plugins.join("third.CSS"), ".three { color: yellow }").unwrap();
        fs::write(plugins.join("script.js"), "throw new Error()").unwrap();
        fs::write(dir.join("invalid.css"), [0xff]).unwrap();
        fs::create_dir(dir.join("folder.css")).unwrap();
        assert_eq!(
            list(&dir)
                .unwrap()
                .into_iter()
                .map(|theme| theme.id)
                .collect::<Vec<_>>(),
            ["a.css", "b.css", "plugins:a.css", "plugins:third.CSS"]
        );

        let config = AppConfig {
            active_themes: [
                "plugins:a.css",
                "../themes/a.css",
                "a.css",
                "b.css",
                "plugins:a.css",
                "plugins:third.CSS",
            ]
            .into_iter()
            .map(String::from)
            .collect(),
            quick_css: "body { background: url(//example.test/x); color: green }".into(),
            ..AppConfig::default()
        };
        let actual = payload(&dir, &config).unwrap();
        assert_eq!(
            actual,
            json!({
                "themes": [
                    { "id": "plugins:a.css", "css": ".two { color: blue }" },
                    { "id": "a.css", "css": ".one { color: red }" },
                    { "id": "plugins:third.CSS", "css": ".three { color: yellow }" },
                ],
                "quickCss": "body { background: denyed-blocked(//example.test/x); color: green }",
            })
        );
    }
}
