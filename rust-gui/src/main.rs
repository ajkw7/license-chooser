// Release builds are GUI-subsystem apps on Windows (no console window).
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::collections::{BTreeMap, BTreeSet};
use std::io::ErrorKind;
use std::path::PathBuf;
use std::time::Duration;

use iced::keyboard::{self, Key, Modifiers};
use iced::widget::{button, column, container, row, scrollable, text, text_input};
use iced::{Element, Fill, Size, Subscription, Task, clipboard, time, window};
use serde::{Deserialize, Serialize};

use license_texts::{LicenseTexts, current_year, write_license};

const LICENSES_JSON: &str = include_str!("../../data/licenses.json");
const TREE_JSON: &str = include_str!("../../data/tree.json");

#[derive(Debug, Clone, Deserialize)]
struct LicenseFile {
    licenses: BTreeMap<String, License>,
}

#[derive(Debug, Clone, Deserialize)]
struct License {
    name: String,
    spdx: String,
    /// Former SPDX IDs, so that a search for one still finds the license.
    #[serde(default)]
    deprecated_ids: Vec<String>,
    category: String,
    description: String,
    permissions: Vec<String>,
    conditions: Vec<String>,
    limitations: Vec<String>,
    url: String,
}

#[derive(Debug, Clone, Deserialize)]
struct DecisionTree {
    start: String,
    nodes: BTreeMap<String, Question>,
}

#[derive(Debug, Clone, Deserialize)]
struct Question {
    #[serde(default)]
    question: String,
    #[serde(default)]
    answers: Vec<Answer>,
}

#[derive(Debug, Clone, Deserialize)]
struct Answer {
    text: String,
    #[serde(default)]
    detail: Option<String>,
    #[serde(default)]
    next: Option<String>,
    #[serde(default)]
    result: Option<String>,
    #[serde(default)]
    explanation: Option<String>,
}

#[derive(Debug, Clone)]
enum Page {
    Home,
    Question,
    Result {
        license_id: String,
        explanation: String,
    },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
enum ThemeChoice {
    #[default]
    System,
    Dark,
    Light,
}

impl ThemeChoice {
    fn next(self) -> Self {
        match self {
            Self::System => Self::Dark,
            Self::Dark => Self::Light,
            Self::Light => Self::System,
        }
    }

    fn label(self) -> &'static str {
        match self {
            Self::System => "Theme: System",
            Self::Dark => "Theme: Dark",
            Self::Light => "Theme: Light",
        }
    }
}

const DEFAULT_WINDOW: (f32, f32) = (860.0, 760.0);
const MIN_WINDOW: (f32, f32) = (540.0, 600.0);
const SYSTEM_THEME_INTERVAL: Duration = Duration::from_secs(2);

/// Persisted preferences (replaces the old Qt `QSettings` store).
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(default)]
struct Settings {
    theme: ThemeChoice,
    width: f32,
    height: f32,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            theme: ThemeChoice::System,
            width: DEFAULT_WINDOW.0,
            height: DEFAULT_WINDOW.1,
        }
    }
}

impl Settings {
    fn path() -> Option<PathBuf> {
        let base = if cfg!(windows) {
            std::env::var_os("APPDATA").map(PathBuf::from)
        } else if cfg!(target_os = "macos") {
            std::env::var_os("HOME")
                .map(|home| PathBuf::from(home).join("Library/Application Support"))
        } else {
            std::env::var_os("XDG_CONFIG_HOME")
                .map(PathBuf::from)
                .or_else(|| {
                    std::env::var_os("HOME").map(|home| PathBuf::from(home).join(".config"))
                })
        }?;
        Some(base.join("License Chooser").join("settings.json"))
    }

    fn load() -> Self {
        Self::path()
            .and_then(|path| std::fs::read_to_string(path).ok())
            .and_then(|raw| serde_json::from_str::<Self>(&raw).ok())
            .unwrap_or_default()
            .sanitized()
    }

    fn save(&self) {
        let Some(path) = Self::path() else { return };
        if let Some(parent) = path.parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        if let Ok(raw) = serde_json::to_string_pretty(self) {
            let _ = std::fs::write(path, raw);
        }
    }

    fn sanitized(mut self) -> Self {
        let valid =
            |v: f32, min: f32, default: f32| if v.is_finite() { v.max(min) } else { default };
        self.width = valid(self.width, MIN_WINDOW.0, DEFAULT_WINDOW.0);
        self.height = valid(self.height, MIN_WINDOW.1, DEFAULT_WINDOW.1);
        self
    }
}

/// Opens an http(s) URL in the default browser without going through a shell.
fn open_url(url: &str) -> Result<(), String> {
    if !(url.starts_with("https://") || url.starts_with("http://")) {
        return Err(format!("refusing to open non-web URL: {url}"));
    }
    let mut command = if cfg!(windows) {
        let mut c = std::process::Command::new("rundll32");
        c.args(["url.dll,FileProtocolHandler", url]);
        c
    } else if cfg!(target_os = "macos") {
        let mut c = std::process::Command::new("open");
        c.arg(url);
        c
    } else {
        let mut c = std::process::Command::new("xdg-open");
        c.arg(url);
        c
    };
    command.spawn().map(|_| ()).map_err(|e| e.to_string())
}

#[derive(Debug, Clone)]
enum Message {
    Start,
    Browse,
    Home,
    Answer(usize),
    Back,
    Restart,
    SearchChanged(String),
    CategorySelected(Option<String>),
    SelectLicense(String),
    CopySpdx(String),
    CopyCurrentSpdx,
    ToggleTheme,
    SystemThemeChanged(bool),
    OpenUrl(String),
    Resized(Size),
    CloseRequested(window::Id),
    YearChanged(String),
    HolderChanged(String),
    SaveLicense,
    FolderChosen {
        text: String,
        folder: Option<PathBuf>,
    },
    ConfirmOverwrite,
    CancelOverwrite,
    CopyNotice(String),
}

/// A save that waits for the user to allow replacing an existing file.
#[derive(Debug, Clone, PartialEq)]
struct PendingSave {
    path: PathBuf,
    text: String,
}

struct App {
    licenses: LicenseFile,
    texts: LicenseTexts,
    tree: DecisionTree,
    page: Page,
    history: Vec<(String, usize)>,
    current_node: String,
    result_origin_questionnaire: bool,
    search: String,
    category_filter: Option<String>,
    selected_license: Option<String>,
    copied_spdx: Option<String>,
    theme: ThemeChoice,
    /// Cached system setting; `system_theme_subscription` keeps it current.
    system_is_dark: bool,
    window_size: Size,
    status: Option<String>,
    year: String,
    holder: String,
    pending_save: Option<PendingSave>,
    save_status: Option<String>,
}

impl App {
    #[cfg(test)]
    fn new() -> Self {
        Self::with_settings(Settings::default())
    }

    fn with_settings(settings: Settings) -> Self {
        let licenses: LicenseFile =
            serde_json::from_str(LICENSES_JSON).expect("bundled license catalog is valid");
        let tree: DecisionTree =
            serde_json::from_str(TREE_JSON).expect("bundled decision tree is valid");
        let current_node = tree.start.clone();
        Self {
            licenses,
            texts: LicenseTexts::load(),
            tree,
            page: Page::Home,
            history: Vec::new(),
            current_node,
            result_origin_questionnaire: true,
            search: String::new(),
            category_filter: None,
            selected_license: None,
            copied_spdx: None,
            theme: settings.theme,
            system_is_dark: win11::system_is_dark(),
            window_size: Size::new(settings.width, settings.height),
            status: None,
            year: current_year().to_string(),
            holder: String::new(),
            pending_save: None,
            save_status: None,
        }
    }

    fn settings(&self) -> Settings {
        Settings {
            theme: self.theme,
            width: self.window_size.width,
            height: self.window_size.height,
        }
        .sanitized()
    }

    fn update(&mut self, message: Message) -> Task<Message> {
        // A pending overwrite and its result belong to the page they were made on.
        if matches!(
            message,
            Message::Start
                | Message::Browse
                | Message::Home
                | Message::Back
                | Message::Restart
                | Message::SelectLicense(_)
                | Message::YearChanged(_)
                | Message::HolderChanged(_)
                | Message::SaveLicense
        ) {
            self.pending_save = None;
            self.save_status = None;
        }
        match message {
            Message::Start => {
                self.restart();
                self.page = Page::Question;
            }
            Message::Browse => self.page = Page::Home,
            Message::Home => {
                self.restart();
                self.search.clear();
                self.category_filter = None;
                self.selected_license = None;
                self.page = Page::Home;
            }
            Message::Answer(index) => {
                if !matches!(self.page, Page::Question) {
                    return Task::none();
                }
                let Some(question) = self.tree.nodes.get(&self.current_node) else {
                    return Task::none();
                };
                let Some(answer) = question.answers.get(index).cloned() else {
                    return Task::none();
                };
                self.history.push((self.current_node.clone(), index));
                if let Some(license_id) = answer.result {
                    self.result_origin_questionnaire = true;
                    self.copied_spdx = None;
                    self.page = Page::Result {
                        license_id,
                        explanation: answer
                            .explanation
                            .unwrap_or_else(|| "Matches your selections.".into()),
                    };
                } else if let Some(next) = answer.next {
                    self.current_node = next;
                }
            }
            Message::Back => {
                if matches!(self.page, Page::Home) {
                    return Task::none();
                }
                self.copied_spdx = None;
                if self.result_origin_questionnaire {
                    if let Some((node, _)) = self.history.pop() {
                        self.current_node = node;
                        self.page = Page::Question;
                    } else {
                        self.page = Page::Home;
                    }
                } else {
                    self.selected_license = None;
                    self.page = Page::Home;
                }
            }
            Message::Restart => {
                self.restart();
                self.page = Page::Question;
            }
            Message::SearchChanged(value) => self.search = value,
            Message::CategorySelected(category) => self.category_filter = category,
            Message::SelectLicense(id) => {
                self.result_origin_questionnaire = false;
                self.selected_license = Some(id.clone());
                self.copied_spdx = None;
                self.page = Page::Result {
                    license_id: id,
                    explanation: String::new(),
                };
            }
            Message::CopySpdx(spdx) => {
                self.copied_spdx = Some(spdx.clone());
                return clipboard::write(spdx);
            }
            Message::CopyCurrentSpdx => {
                if let Page::Result { license_id, .. } = &self.page
                    && let Some(license) = self.licenses.licenses.get(license_id)
                {
                    let spdx = license.spdx.clone();
                    self.copied_spdx = Some(spdx.clone());
                    return clipboard::write(spdx);
                }
            }
            Message::ToggleTheme => {
                self.theme = self.theme.next();
                self.settings().save();
            }
            Message::SystemThemeChanged(dark) => self.system_is_dark = dark,
            Message::OpenUrl(url) => {
                self.status = open_url(&url)
                    .err()
                    .map(|e| format!("Could not open browser: {e}"));
            }
            Message::Resized(size) => self.window_size = size,
            Message::CloseRequested(id) => {
                self.settings().save();
                return window::close(id);
            }
            Message::YearChanged(year) => self.year = year,
            Message::HolderChanged(holder) => self.holder = holder,
            Message::SaveLicense => {
                let Page::Result { license_id, .. } = &self.page else {
                    return Task::none();
                };
                match self.texts.render(license_id, &self.year, &self.holder) {
                    Ok(text) => {
                        let dialog = rfd::AsyncFileDialog::new()
                            .set_title("Choose the project folder for LICENSE")
                            .pick_folder();
                        return Task::perform(dialog, move |folder| Message::FolderChosen {
                            text: text.clone(),
                            folder: folder.map(|folder| folder.path().to_path_buf()),
                        });
                    }
                    Err(error) => self.save_status = Some(error),
                }
            }
            Message::FolderChosen { text, folder } => {
                if let Some(folder) = folder {
                    let path = folder.join("LICENSE");
                    self.save(PendingSave { path, text }, false);
                }
            }
            Message::ConfirmOverwrite => {
                if let Some(pending) = self.pending_save.take() {
                    self.save(pending, true);
                }
            }
            Message::CancelOverwrite => {
                self.pending_save = None;
                self.save_status = Some("Nothing was saved.".into());
            }
            Message::CopyNotice(notice) => return clipboard::write(notice),
        }
        Task::none()
    }

    fn save(&mut self, save: PendingSave, overwrite: bool) {
        self.save_status = match write_license(&save.path, &save.text, overwrite) {
            Ok(()) => Some(format!("Saved to {}", save.path.display())),
            Err(error) if !overwrite && error.kind() == ErrorKind::AlreadyExists => {
                self.pending_save = Some(save);
                None
            }
            Err(error) => Some(format!("Could not save {}: {error}", save.path.display())),
        };
    }

    fn restart(&mut self) {
        self.history.clear();
        self.current_node = self.tree.start.clone();
        self.result_origin_questionnaire = true;
        self.selected_license = None;
        self.copied_spdx = None;
    }

    fn subscription(&self) -> Subscription<Message> {
        Subscription::batch([
            window::resize_events().map(|(_, size)| Message::Resized(size)),
            window::close_requests().map(Message::CloseRequested),
            Self::keyboard_subscription(),
            self.system_theme_subscription(),
        ])
    }

    /// Checks the system theme on iced's executor, off the UI thread, and only
    /// reports changes. winit's own theme event is not usable here: iced sets a
    /// window theme to match ours, and winit then ignores system changes.
    fn system_theme_subscription(&self) -> Subscription<Message> {
        time::every(SYSTEM_THEME_INTERVAL)
            .with(self.system_is_dark)
            .filter_map(|(known, _)| Self::system_theme_change(known))
    }

    fn system_theme_change(known: bool) -> Option<Message> {
        let dark = win11::system_is_dark();
        (dark != known).then_some(Message::SystemThemeChanged(dark))
    }

    fn is_dark(&self) -> bool {
        match self.theme {
            ThemeChoice::System => self.system_is_dark,
            ThemeChoice::Dark => true,
            ThemeChoice::Light => false,
        }
    }

    fn keyboard_subscription() -> Subscription<Message> {
        keyboard::listen().filter_map(|event| match event {
            keyboard::Event::KeyPressed { key, modifiers, .. } => match key {
                Key::Named(keyboard::key::Named::Backspace) => Some(Message::Back),
                Key::Character(ref c)
                    if modifiers.contains(Modifiers::CTRL) && c.eq_ignore_ascii_case("c") =>
                {
                    Some(Message::CopyCurrentSpdx)
                }
                Key::Character(ref c) if modifiers.is_empty() => {
                    let digit = c.chars().next().and_then(|ch| ch.to_digit(10))?;
                    (1..=9)
                        .contains(&digit)
                        .then_some(Message::Answer((digit - 1) as usize))
                }
                _ => None,
            },
            _ => None,
        })
    }

    fn view(&self) -> Element<'_, Message> {
        let header = row![
            button(text("License Chooser").size(22)).on_press(Message::Home),
            button("Questionnaire").on_press(Message::Start),
            button("Browse licenses").on_press(Message::Browse),
            button(self.theme.label()).on_press(Message::ToggleTheme),
        ]
        .spacing(12)
        .padding(16);
        let content = match &self.page {
            Page::Home => self.home_view(),
            Page::Question => self.question_view(),
            Page::Result {
                license_id,
                explanation,
            } => self.result_view(license_id, explanation),
        };
        let mut body = column![header].spacing(18).padding(20);
        if let Some(status) = &self.status {
            body = body.push(text(status));
        }
        container(body.push(content))
            .width(Fill)
            .height(Fill)
            .into()
    }

    fn home_view(&self) -> Element<'_, Message> {
        let categories: BTreeSet<String> = self
            .licenses
            .licenses
            .values()
            .map(|license| license.category.clone())
            .collect();
        let mut category_row = row![
            button(if self.category_filter.is_none() {
                "All (active)"
            } else {
                "All"
            })
            .on_press(Message::CategorySelected(None)),
        ]
        .spacing(8);
        for category in categories {
            let active = self.category_filter.as_deref() == Some(category.as_str());
            let label = if active {
                format!("{category} ✓")
            } else {
                category.clone()
            };
            category_row = category_row
                .push(button(text(label)).on_press(Message::CategorySelected(Some(category))));
        }

        let mut entries = column![
            text("Choose an open source license with confidence").size(30),
            text(format!(
                "{} licenses in the catalog",
                self.licenses.licenses.len()
            )),
            row![
                button("Start the questionnaire").on_press(Message::Start),
                text_input(
                    "Search name, SPDX ID, category, or description",
                    &self.search
                )
                .on_input(Message::SearchChanged)
                .width(Fill)
            ]
            .spacing(12),
            scrollable(category_row).direction(scrollable::Direction::Horizontal(
                scrollable::Scrollbar::default()
            )),
        ]
        .spacing(16);
        for (id, license) in self.filtered_licenses() {
            entries = entries.push(
                button(
                    row![
                        column![
                            text(&license.name).size(18),
                            text(format!("{} · {}", license.spdx, license.category)),
                            text(&license.description).size(14)
                        ]
                        .spacing(4),
                        text("View →")
                    ]
                    .spacing(20)
                    .width(Fill),
                )
                .width(Fill)
                .padding(12)
                .on_press(Message::SelectLicense(id.clone())),
            );
        }
        container(scrollable(entries).height(Fill))
            .width(Fill)
            .height(Fill)
            .into()
    }

    fn filtered_licenses(&self) -> Vec<(&String, &License)> {
        let query = self.search.to_lowercase();
        self.licenses
            .licenses
            .iter()
            .filter(|(id, license)| {
                let category_ok = self
                    .category_filter
                    .as_deref()
                    .is_none_or(|cat| license.category == cat);
                if !category_ok {
                    return false;
                }
                if query.is_empty() {
                    return true;
                }
                let haystack = format!(
                    "{} {} {} {} {}",
                    id,
                    license.deprecated_ids.join(" "),
                    license.name,
                    license.category,
                    license.description
                )
                .to_lowercase();
                haystack.contains(&query)
            })
            .collect()
    }

    fn question_view(&self) -> Element<'_, Message> {
        let Some(question) = self.tree.nodes.get(&self.current_node) else {
            return column![
                text("Question not found"),
                button("Start over").on_press(Message::Restart)
            ]
            .into();
        };
        let mut content = column![
            text(format!("Question {}", self.history.len() + 1)).size(14),
            text(&question.question).size(28),
        ]
        .spacing(16);
        for (index, answer) in question.answers.iter().enumerate() {
            content = content.push(
                button(
                    column![
                        text(&answer.text).size(17),
                        text(answer.detail.as_deref().unwrap_or("")).size(14)
                    ]
                    .spacing(5),
                )
                .width(Fill)
                .padding(14)
                .on_press(Message::Answer(index)),
            );
        }
        content = content.push(
            row![
                button("Back").on_press(Message::Back),
                button("Start over").on_press(Message::Restart)
            ]
            .spacing(10),
        );
        container(content).width(Fill).max_width(850).into()
    }

    fn result_view(&self, id: &str, explanation: &str) -> Element<'_, Message> {
        let Some(license) = self.licenses.licenses.get(id) else {
            return column![
                text(format!("License not found: {id}")),
                button("Back").on_press(Message::Back)
            ]
            .into();
        };
        let mut detail = column![
            text(if self.result_origin_questionnaire {
                "Recommended license"
            } else {
                "License details"
            })
            .size(14),
            text(format!("{} ({})", license.name, license.spdx)).size(30),
            text(format!("Category: {}", license.category)),
            text(&license.description).size(16),
        ]
        .spacing(14);
        if !explanation.is_empty() {
            detail = detail.push(text(format!("Why: {explanation}")));
        }
        let copy_label = if self.copied_spdx.as_deref() == Some(license.spdx.as_str()) {
            format!("Copied {} ✓", license.spdx)
        } else {
            format!("Copy SPDX ({})", license.spdx)
        };
        detail = detail
            .push(detail_list("Permissions", &license.permissions))
            .push(detail_list("Conditions", &license.conditions))
            .push(detail_list("Limitations", &license.limitations))
            .push(text(format!("Details: {}", license.url)))
            .push(
                row![
                    button(text(copy_label)).on_press(Message::CopySpdx(license.spdx.clone())),
                    button("Open license page").on_press(Message::OpenUrl(license.url.clone())),
                    button("Back").on_press(Message::Back),
                    button("New recommendation").on_press(Message::Restart)
                ]
                .spacing(10),
            )
            .push(self.save_view(id));
        container(scrollable(detail).height(Fill))
            .width(Fill)
            .max_width(850)
            .into()
    }

    fn save_view(&self, id: &str) -> Element<'_, Message> {
        let mut section = column![text("Save LICENSE").size(19)].spacing(10);
        let notice = self.texts.notice(id, &self.year, &self.holder);
        if self.texts.needs_holder(id) || notice.is_some() {
            section = section.push(
                row![
                    text_input("Year", &self.year)
                        .on_input(Message::YearChanged)
                        .width(120),
                    text_input("Copyright holder", &self.holder)
                        .on_input(Message::HolderChanged)
                        .width(Fill),
                ]
                .spacing(10),
            );
        }
        let remaining = self.texts.remaining(id);
        if !remaining.is_empty() {
            section = section.push(text(format!(
                "Fill in these placeholders in the saved file yourself: {}",
                remaining.join(", ")
            )));
        }
        section = section.push(button("Save LICENSE…").on_press(Message::SaveLicense));
        if let Some(pending) = &self.pending_save {
            section = section
                .push(text(format!(
                    "{} already exists. Replace it?",
                    pending.path.display()
                )))
                .push(
                    row![
                        button("Replace").on_press(Message::ConfirmOverwrite),
                        button("Keep the existing file").on_press(Message::CancelOverwrite),
                    ]
                    .spacing(10),
                );
        }
        if let Some(status) = &self.save_status {
            section = section.push(text(status));
        }
        if let Some(notice) = notice {
            section = section
                .push(text(
                    "The license text is saved unmodified. Put this notice in your source files:",
                ))
                .push(text(notice.clone()).size(14))
                .push(button("Copy notice").on_press(Message::CopyNotice(notice)));
        }
        section.into()
    }
}

fn detail_list<'a>(title: &'a str, values: &'a [String]) -> Element<'a, Message> {
    let mut section = column![text(title).size(19)].spacing(5);
    if values.is_empty() {
        section = section.push(text("None listed"));
    } else {
        for value in values {
            section = section.push(text(format!("• {value}")));
        }
    }
    section.into()
}

mod license_texts;
mod win11;

fn main() -> iced::Result {
    let settings = Settings::load();
    iced::application(move || App::with_settings(settings), App::update, App::view)
        .title("License Chooser")
        .subscription(App::subscription)
        .theme(|app: &App| Some(win11::theme(app.is_dark())))
        .default_font(win11::FONT)
        .window(window::Settings {
            size: Size::new(settings.width, settings.height),
            min_size: Some(Size::new(MIN_WINDOW.0, MIN_WINDOW.1)),
            exit_on_close_request: false,
            ..window::Settings::default()
        })
        .run()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bundled_catalog_and_tree_load_cleanly() {
        let app = App::new();
        assert!(!app.licenses.licenses.is_empty());
        assert!(app.tree.nodes.contains_key(&app.tree.start));
    }

    #[test]
    fn system_theme_is_cached_and_updated_by_message() {
        let mut app = App::new();
        app.theme = ThemeChoice::System;
        for dark in [true, false] {
            let _ = app.update(Message::SystemThemeChanged(dark));
            assert_eq!(app.is_dark(), dark);
        }
        // An explicit choice wins over the system setting.
        app.theme = ThemeChoice::Dark;
        assert!(app.is_dark());
    }

    #[test]
    fn system_theme_check_reports_only_changes() {
        let mut app = App::new();
        let actual = app.system_is_dark;
        assert!(App::system_theme_change(actual).is_none());

        app.system_is_dark = !actual;
        let message = App::system_theme_change(app.system_is_dark).expect("change is reported");
        let _ = app.update(message);
        assert_eq!(app.system_is_dark, actual);
    }

    #[cfg(windows)]
    #[test]
    fn system_theme_matches_reg_query() {
        let output = std::process::Command::new("reg")
            .args([
                "query",
                r"HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                "/v",
                "AppsUseLightTheme",
            ])
            .output()
            .unwrap();
        let light = String::from_utf8_lossy(&output.stdout)
            .trim_end()
            .ends_with("0x1");
        assert_eq!(win11::system_is_dark(), !light);
    }

    #[test]
    fn search_and_category_filter_narrow_results() {
        let mut app = App::new();
        let all_count = app.filtered_licenses().len();
        assert!(all_count > 10);

        app.search = "mit".into();
        let mit_results = app.filtered_licenses();
        assert!(!mit_results.is_empty());
        assert!(mit_results.len() < all_count);
        assert!(
            mit_results
                .iter()
                .any(|(id, _)| id.eq_ignore_ascii_case("mit"))
        );

        app.search.clear();
        let first_category = app
            .licenses
            .licenses
            .values()
            .next()
            .unwrap()
            .category
            .clone();
        app.category_filter = Some(first_category.clone());
        let cat_results = app.filtered_licenses();
        assert!(!cat_results.is_empty());
        assert!(
            cat_results
                .iter()
                .all(|(_, l)| l.category == first_category)
        );
    }

    #[test]
    fn deprecated_ids_are_found_and_gpl_asks_for_the_version_range() {
        let mut app = App::new();
        app.search = "gpl-2.0+".into();
        let found: Vec<_> = app
            .filtered_licenses()
            .iter()
            .map(|(id, _)| id.as_str())
            .collect();
        assert_eq!(found, ["GPL-2.0-or-later"]);

        // Software, strong copyleft, GPL, version 3, then "or later" / "only".
        for (choice, expected) in [(0, "GPL-3.0-or-later"), (1, "GPL-3.0-only")] {
            let _ = app.update(Message::Start);
            for answer in [0, 2, 0, 0, choice] {
                assert!(matches!(app.page, Page::Question));
                let _ = app.update(Message::Answer(answer));
            }
            assert!(matches!(&app.page, Page::Result { license_id, .. } if license_id == expected));
        }
    }

    #[test]
    fn every_catalog_entry_has_a_text() {
        let app = App::new();
        for id in app.licenses.licenses.keys() {
            assert!(app.texts.render(id, "2026", "Ada Lovelace").is_ok(), "{id}");
        }
    }

    #[test]
    fn saving_asks_before_replacing_a_file() {
        let folder = std::env::temp_dir().join(format!("license-chooser-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        let path = folder.join("LICENSE");
        let _ = std::fs::remove_file(&path);
        let chosen = |text: &str| Message::FolderChosen {
            text: text.into(),
            folder: Some(folder.clone()),
        };
        let content = || std::fs::read_to_string(&path).unwrap();

        let mut app = App::new();
        let _ = app.update(Message::SelectLicense("MIT".into()));
        let _ = app.update(chosen("first"));
        assert_eq!(content(), "first");
        assert!(app.pending_save.is_none());

        let _ = app.update(chosen("second"));
        assert!(app.pending_save.is_some());
        assert_eq!(content(), "first");
        let _ = app.update(Message::CancelOverwrite);
        let _ = app.update(Message::ConfirmOverwrite);
        assert_eq!(content(), "first");

        // Leaving the page drops the question, so a later click cannot answer it.
        let _ = app.update(chosen("second"));
        let _ = app.update(Message::Browse);
        let _ = app.update(Message::ConfirmOverwrite);
        assert_eq!(content(), "first");

        let _ = app.update(chosen("second"));
        let _ = app.update(Message::ConfirmOverwrite);
        assert_eq!(content(), "second");
        assert!(app.pending_save.is_none());
        std::fs::remove_dir_all(&folder).unwrap();
    }

    #[test]
    fn saving_without_a_holder_explains_what_is_missing() {
        let mut app = App::new();
        let _ = app.update(Message::SelectLicense("MIT".into()));
        let _ = app.update(Message::SaveLicense);
        assert!(app.save_status.as_deref().unwrap().contains("holder"));
    }

    #[test]
    fn questionnaire_navigation_and_back_work() {
        let mut app = App::new();
        let _ = app.update(Message::Start);
        assert!(matches!(app.page, Page::Question));
        let start_node = app.current_node.clone();

        let _ = app.update(Message::Answer(0));
        assert_eq!(app.history.len(), 1);

        let _ = app.update(Message::Back);
        assert_eq!(app.current_node, start_node);
        assert!(matches!(app.page, Page::Question));
    }

    #[test]
    fn keyboard_shortcuts_do_not_hijack_home_or_result_pages() {
        let mut app = App::new();
        assert!(matches!(app.page, Page::Home));

        // Typing a digit on Home must not answer the background questionnaire.
        let _ = app.update(Message::Answer(0));
        assert!(matches!(app.page, Page::Home));
        assert!(app.history.is_empty());

        // Advance once, browse back to Home, then press Backspace: must stay on Home.
        let _ = app.update(Message::Start);
        let _ = app.update(Message::Answer(0));
        let _ = app.update(Message::Browse);
        assert!(matches!(app.page, Page::Home));
        let _ = app.update(Message::Back);
        assert!(matches!(app.page, Page::Home));

        // Digit shortcuts on Result must not mutate questionnaire state.
        let _ = app.update(Message::SelectLicense("MIT".into()));
        let history_len = app.history.len();
        let _ = app.update(Message::Answer(0));
        assert!(matches!(
            app.page,
            Page::Result { ref license_id, .. } if license_id == "MIT"
        ));
        assert_eq!(app.history.len(), history_len);
    }

    #[test]
    fn back_after_catalog_view_then_questionnaire_returns_to_previous_question() {
        let mut app = App::new();
        let _ = app.update(Message::SelectLicense("MIT".into()));
        assert!(!app.result_origin_questionnaire);

        let _ = app.update(Message::Start);
        let start_node = app.current_node.clone();
        let _ = app.update(Message::Answer(0));
        assert_ne!(app.current_node, start_node);

        let _ = app.update(Message::Back);
        assert!(matches!(app.page, Page::Question));
        assert_eq!(app.current_node, start_node);
    }
}
