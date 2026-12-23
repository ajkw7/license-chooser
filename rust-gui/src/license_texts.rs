//! License texts from `data/texts.json`, verbatim from the SPDX License List.
//! Only licenses with a `fill` list have placeholders that belong in the saved
//! text; all others are returned unmodified. `app/license_texts.py` does the same.

use std::collections::BTreeMap;
use std::fs::File;
use std::io::{self, Write};
use std::path::Path;

use serde::Deserialize;

const TEXTS_JSON: &str = include_str!("../../data/texts.json");

#[derive(Debug, Deserialize)]
pub struct LicenseTexts {
    licenses: BTreeMap<String, Entry>,
    texts: BTreeMap<String, Text>,
}

#[derive(Debug, Deserialize)]
struct Entry {
    text: String,
    fill: Option<Vec<(String, String)>>,
    /// Placeholders in the text that year and holder do not cover.
    #[serde(default)]
    remaining: Vec<String>,
    /// Suggested header for source files; not part of the license text.
    notice: Option<String>,
    #[serde(default)]
    notice_fill: Vec<(String, String)>,
}

#[derive(Debug, Deserialize)]
struct Text {
    text: String,
}

impl LicenseTexts {
    pub fn load() -> Self {
        serde_json::from_str(TEXTS_JSON).expect("bundled license texts are valid")
    }

    pub fn needs_holder(&self, id: &str) -> bool {
        self.licenses
            .get(id)
            .is_some_and(|entry| entry.fill.is_some())
    }

    pub fn remaining(&self, id: &str) -> &[String] {
        self.licenses
            .get(id)
            .map_or(&[], |entry| entry.remaining.as_slice())
    }

    pub fn notice(&self, id: &str, year: &str, holder: &str) -> Option<String> {
        let entry = self.licenses.get(id)?;
        let or = |value: &str, default: &str| match value.trim() {
            "" => default.to_owned(),
            value => value.to_owned(),
        };
        Some(fill(
            entry.notice.as_ref()?,
            &entry.notice_fill,
            &or(year, "<year>"),
            &or(holder, "<copyright holder>"),
        ))
    }

    pub fn render(&self, id: &str, year: &str, holder: &str) -> Result<String, String> {
        let entry = self
            .licenses
            .get(id)
            .ok_or_else(|| format!("There is no text for {id}."))?;
        let mut text = self.texts[&entry.text].text.clone();
        if let Some(replacements) = &entry.fill {
            let (year, holder) = (year.trim(), holder.trim());
            if !is_year(year) {
                return Err("Enter a year such as 2026, 2024-2026 or 2024, 2026.".into());
            }
            if holder.is_empty() || holder.contains(char::is_control) {
                return Err("Enter the copyright holder.".into());
            }
            text = fill(&text, replacements, year, holder);
        }
        if !text.ends_with('\n') {
            text.push('\n');
        }
        Ok(text)
    }
}

fn is_year(value: &str) -> bool {
    value
        .split(['-', ','])
        .enumerate()
        .map(|(index, part)| match index {
            0 => part,
            _ => part.strip_prefix(' ').unwrap_or(part),
        })
        .all(|part| part.len() == 4 && part.bytes().all(|byte| byte.is_ascii_digit()))
}

fn fill(text: &str, replacements: &[(String, String)], year: &str, holder: &str) -> String {
    let mut text = text.to_owned();
    for (placeholder, replacement) in replacements {
        text = text.replace(placeholder, replacement);
    }
    // The holder goes in last, so nothing in it is taken for a placeholder.
    text.replace("{year}", year).replace("{holder}", holder)
}

/// Fails with `AlreadyExists` rather than replacing a file, unless `overwrite` is set.
pub fn write_license(path: &Path, text: &str, overwrite: bool) -> io::Result<()> {
    let mut file = if overwrite {
        File::create(path)?
    } else {
        File::create_new(path)?
    };
    file.write_all(text.as_bytes())
}

/// The current year in UTC.
pub fn current_year() -> u64 {
    let days = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_or(0, |elapsed| elapsed.as_secs() / 86_400);
    year_of(days)
}

fn year_of(mut days_since_1970: u64) -> u64 {
    let mut year = 1970;
    loop {
        let leap = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
        let length = if leap { 366 } else { 365 };
        if days_since_1970 < length {
            return year;
        }
        days_since_1970 -= length;
        year += 1;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_text_renders_and_only_fillable_ones_change() {
        let texts = LicenseTexts::load();
        for (id, entry) in &texts.licenses {
            let source = &texts.texts[&entry.text].text;
            let text = texts.render(id, "2024-2026", "Ada Lovelace").unwrap();
            assert!(!text.contains("{year}") && !text.contains("{holder}"));
            match &entry.fill {
                None => assert_eq!(text.trim_end(), source.trim_end(), "{id}"),
                Some(fill) => {
                    assert!(text.contains("2024-2026"), "{id}");
                    assert!(text.contains("Ada Lovelace"), "{id}");
                    for (placeholder, _) in fill {
                        assert!(source.contains(placeholder), "{id}: {placeholder}");
                    }
                    assert!(texts.render(id, "2026", " ").is_err(), "{id}");
                }
            }
        }
        assert!(texts.render("GPL-3.0-or-later", "", "").is_ok());
    }

    #[test]
    fn holder_is_inserted_literally() {
        let texts = LicenseTexts::load();
        let text = texts.render("MIT", "2026", "{year} <year> & Co").unwrap();
        assert!(text.contains("Copyright (c) 2026 {year} <year> & Co\n"));
    }

    #[test]
    fn notices_are_separate_and_match_the_chosen_version() {
        let texts = LicenseTexts::load();
        let notice = |id| texts.notice(id, "2026", "Ada Lovelace").unwrap();
        assert!(notice("GPL-3.0-or-later").contains("Copyright (C) 2026 Ada Lovelace"));
        assert!(notice("GPL-3.0-or-later").contains("any later version"));
        assert!(!notice("GPL-3.0-only").contains("any later version"));
        assert!(notice("Apache-2.0").starts_with("Copyright 2026 Ada Lovelace\n"));
        assert!(texts.notice("MIT", "2026", "Ada Lovelace").is_none());
    }

    #[test]
    fn years_are_checked() {
        for year in ["2026", "2024-2026", "2024, 2026", "2024,2026"] {
            assert!(is_year(year), "{year}");
        }
        for year in ["", "26", "2026-", "year", "2024 - 2026", " 2026"] {
            assert!(!is_year(year), "{year}");
        }
        assert_eq!(year_of(0), 1970);
        assert_eq!(year_of(365 * 2 + 365), 1972); // 31 December of a leap year
        assert_eq!(year_of(365 * 2 + 366), 1973);
        assert!(current_year() >= 2026);
    }
}
