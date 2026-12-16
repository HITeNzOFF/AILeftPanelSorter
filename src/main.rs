#![cfg_attr(target_os = "windows", windows_subsystem = "windows")]
mod ai;
mod profile;
mod ui;
use ai::Settings;
use eframe::egui::{self, *};
use profile::{Profile, Result, SEP};
use std::{
    collections::HashSet,
    fs,
    path::PathBuf,
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
        mpsc::{Receiver, channel},
    },
};
const NAME: &str = "AI Left Panel Sorter";
const ICON: &[u8] = include_bytes!("../assets/logo.png");
type Job = (Receiver<Result<Vec<String>>>, Arc<AtomicBool>);
struct App {
    p: Profile,
    cfg: Settings,
    host: bool,
    logo: TextureHandle,
    page: usize,
    query: String,
    filter: usize,
    selected: Option<usize>,
    proposal: Vec<String>,
    changes: HashSet<String>,
    status: String,
    error: bool,
    job: Option<Job>,
    edit: Option<(usize, bool, String)>,
    changed: Arc<AtomicBool>,
}
fn profile_args() -> Result<Option<(Profile, bool)>> {
    let mut args = std::env::args_os().skip(1);
    let (mut host, mut path, mut mods) = (false, None, None);
    while let Some(k) = args.next() {
        match k.to_str() {
            Some("--mo2") => host = true,
            Some("--profile") => path = args.next().map(PathBuf::from),
            Some("--mods") => mods = args.next().map(PathBuf::from),
            _ => return Err("Use --profile <modlist.txt> --mods <mods folder>.".into()),
        }
    }
    if !host {
        if !confirm(
            "Offline profile",
            "Undeploy mods in Amethyst and close the manager first. Reopen and deploy after editing. Vortex profiles are unsupported.",
        ) {
            return Ok(None);
        }
        if path.is_none() {
            path = rfd::FileDialog::new()
                .set_title("Select the profile's modlist.txt")
                .pick_file()
        }
        if path.is_none() {
            return Ok(None);
        }
        if mods.is_none() {
            mods = rfd::FileDialog::new()
                .set_title("Select the mod staging directory")
                .pick_folder()
        }
        if mods.is_none() {
            return Ok(None);
        }
    }
    let p = Profile::open(
        path.ok_or("Missing profile path.")?,
        mods.ok_or("Missing mods directory.")?,
    )?;
    Ok(Some((p, host)))
}
fn confirm(title: &str, msg: &str) -> bool {
    rfd::MessageDialog::new()
        .set_title(title)
        .set_description(msg)
        .set_buttons(rfd::MessageButtons::OkCancel)
        .show()
        == rfd::MessageDialogResult::Ok
}
fn main() {
    if let Err(e) = run() {
        rfd::MessageDialog::new()
            .set_title(NAME)
            .set_level(rfd::MessageLevel::Error)
            .set_description(e)
            .show();
    }
}
fn run() -> Result<()> {
    let Some((p, host)) = profile_args()? else {
        return Ok(());
    };
    let changed = Arc::new(AtomicBool::new(false));
    let signal = changed.clone();
    let icon = eframe::icon_data::from_png_bytes(ICON).map_err(|e| e.to_string())?;
    let opts = eframe::NativeOptions {
        viewport: ViewportBuilder::default()
            .with_icon(icon)
            .with_inner_size([1130., 735.])
            .with_min_inner_size([900., 580.]),
        ..Default::default()
    };
    eframe::run_native(
        NAME,
        opts,
        Box::new(move |cc| {
            ui::theme(&cc.egui_ctx);
            let mut cfg: Settings = match fs::read(p.path.with_file_name("alps.json")) {
                Ok(bytes) => serde_json::from_slice(&bytes)?,
                Err(e) if e.kind() == std::io::ErrorKind::NotFound => Settings::default(),
                Err(e) => return Err(e.into()),
            };
            if cfg.provider >= ai::PRESETS.len() {
                cfg.provider = 0;
                cfg.model = ai::PRESETS[0].2.into()
            }
            cfg.locks
                .retain(|n| p.flags.contains_key(n) && !p.protected(n));
            let logo = cc.egui_ctx.load_texture(
                "mark",
                ColorImage::from_rgba_unmultiplied(
                    [256, 256],
                    &image::load_from_memory(ICON)?.to_rgba8(),
                ),
                Default::default(),
            );
            Ok(Box::new(App {
                proposal: p.order.clone(),
                p,
                host,
                cfg,
                logo,
                changed: signal,
                page: 0,
                filter: 0,
                query: String::new(),
                selected: None,
                changes: HashSet::new(),
                status: "Lower rows take priority".into(),
                error: false,
                edit: None,
                job: None,
            }))
        }),
    )
    .map_err(|e| e.to_string())?;
    if host && changed.load(Ordering::Relaxed) {
        std::process::exit(10)
    }
    Ok(())
}
impl App {
    fn message(&mut self, s: impl Into<String>, error: bool) {
        self.status = s.into();
        self.error = error
    }
    fn save(&mut self) {
        let path = self.p.path.with_file_name("alps.json");
        let mut settings = self.cfg.clone();
        if !ai::url_ok(&settings.custom) {
            settings.custom.clear()
        }
        if let Err(e) = profile::atomic(&path, &serde_json::to_vec_pretty(&settings).unwrap()) {
            self.message(format!("Could not save settings: {e}"), true)
        }
    }
    fn locks(&self) -> HashSet<String> {
        self.cfg
            .locks
            .iter()
            .cloned()
            .chain(self.p.order.iter().filter(|n| self.p.protected(n)).cloned())
            .collect()
    }
    fn preview(&mut self, result: Result<Vec<String>>) {
        match result.and_then(|v| self.p.validate(&v, &self.cfg.locks).map(|_| v)) {
            Ok(v) => {
                self.changes = profile::moved(&self.p.order, &v);
                self.proposal = v;
                self.message(
                    if self.proposal == self.p.order {
                        "No pending changes"
                    } else {
                        "Review before applying"
                    },
                    false,
                )
            }
            Err(e) => self.message(e, true),
        }
    }
    fn analyze(&mut self, ctx: &Context) {
        if self.proposal != self.p.order
            && !confirm(
                "New analysis",
                "Replace the current preview if analysis succeeds?",
            )
        {
            return;
        }
        self.save();
        let (cfg, order, locked) = (self.cfg.clone(), self.p.order.clone(), self.locks());
        let (tx, rx) = channel();
        let cancel = Arc::new(AtomicBool::new(false));
        self.job = Some((rx, cancel.clone()));
        self.message("Waiting for the model…", false);
        let c = ctx.clone();
        std::thread::spawn(move || {
            let _ = tx.send(ai::request(cfg, order, locked, cancel));
            c.request_repaint();
        });
    }
    fn write(&mut self, restore: bool) {
        let action = if restore {
            "Restore the previous modlist.txt? This resets the order and enabled states. Separator folders will remain on disk."
        } else {
            "Apply the preview to modlist.txt? A backup will be saved first. Check overwrite priorities before continuing."
        };
        if !confirm(
            if restore {
                "Restore backup"
            } else {
                "Apply order"
            },
            action,
        ) {
            return;
        }
        match self.p.commit(
            (!restore).then_some(self.proposal.as_slice()),
            &self.cfg.locks,
        ) {
            Ok(()) => {
                self.changed.store(true, Ordering::Relaxed);
                self.proposal.clone_from(&self.p.order);
                self.changes.clear();
                self.selected = None;
                self.filter = 0;
                self.query.clear();
                self.cfg.locks.retain(|n| self.p.flags.contains_key(n));
                self.page = 0;
                self.message(
                    if self.host {
                        "Saved. Close this window to refresh MO2."
                    } else {
                        "Saved. Reopen the manager and deploy."
                    },
                    false,
                );
                self.save()
            }
            Err(e) => self.message(e, true),
        }
    }
    fn nudge(&mut self, delta: isize) {
        if let Some(i) = self.selected
            && let Some(j) = i.checked_add_signed(delta)
            && j < self.proposal.len()
        {
            let mut next = self.proposal.clone();
            next.swap(i, j);
            self.preview(Ok(next));
            if !self.error {
                self.selected = Some(j)
            }
        }
    }
    fn pin(&mut self, n: String, lock: bool) {
        if lock
            && self.p.order.iter().position(|v| *v == n)
                != self.proposal.iter().position(|v| *v == n)
        {
            self.message("Reset the preview before pinning a moved row.", true);
            return;
        }
        if lock {
            self.cfg.locks.insert(n);
        } else {
            self.cfg.locks.remove(&n);
        }
        self.save()
    }
    fn export(&mut self) {
        if let Some(path) = rfd::FileDialog::new()
            .add_filter("JSON", &["json"])
            .add_filter("Tab-separated values", &["tsv"])
            .set_file_name("overwrite-preview.json")
            .save_file()
        {
            if path.extension().is_none_or(|x| x != "tsv" && x != "json")
                || path
                    .file_name()
                    .is_some_and(|x| x.eq_ignore_ascii_case("alps.json"))
            {
                self.message(
                    "Choose a .json or .tsv file outside the settings file.",
                    true,
                );
                return;
            }
            let mut s = String::from("Position\tCurrent\tProposed\n");
            for i in 0..self.p.order.len().max(self.proposal.len()) {
                let cell = |v: &Vec<String>| {
                    v.get(i)
                        .map(|n| {
                            if n.starts_with(['=', '+', '-', '@']) {
                                format!("'{n}")
                            } else {
                                n.clone()
                            }
                        })
                        .unwrap_or_default()
                };
                s += &format!(
                    "{}\t{}\t{}\n",
                    i + 1,
                    cell(&self.p.order),
                    cell(&self.proposal)
                )
            }
            if path.extension().is_some_and(|x| x == "json") {
                s=serde_json::to_string_pretty(&serde_json::json!({
                    "profile":self.p.path.parent().and_then(|p|p.file_name()).map(|n|n.to_string_lossy()),
                    "order_low_to_high":self.proposal,"moved":self.changes,"applied":false
                })).unwrap();
            }
            match profile::atomic(&path, s.as_bytes()) {
                Ok(()) => self.message("Preview exported", false),
                Err(e) => self.message(e.to_string(), true),
            }
        }
    }
}
impl eframe::App for App {
    fn update(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        if let Some((rx, _)) = &self.job {
            let res = match rx.try_recv() {
                Ok(r) => Some(r),
                Err(std::sync::mpsc::TryRecvError::Disconnected) => {
                    Some(Err("Request interrupted".into()))
                }
                _ => None,
            };
            if let Some(result) = res {
                self.job = None;
                self.selected = None;
                self.preview(result)
            }
        }
        self.draw(ctx)
    }
    fn on_exit(&mut self, _: Option<&eframe::glow::Context>) {
        self.save()
    }
}

#[cfg(test)]
mod tests;
