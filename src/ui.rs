use super::*;
const BG: Color32 = Color32::from_rgb(16, 18, 21);
const SIDE: Color32 = Color32::from_rgb(26, 29, 33);
const LINE: Color32 = Color32::from_rgb(51, 56, 64);
const TEXT: Color32 = Color32::from_rgb(237, 241, 247);
const MUTED: Color32 = Color32::from_rgb(166, 178, 195);
const ACCENT: Color32 = Color32::from_rgb(133, 222, 215);
const ACTIVE: Color32 = Color32::from_rgb(42, 47, 55);
fn bold(size: f32) -> FontId {
    FontId::new(size, FontFamily::Name("Onest SemiBold".into()))
}
pub fn theme(ctx: &Context) {
    let mut fonts = FontDefinitions::default();
    let sans = FontFamily::Proportional;
    fonts
        .families
        .insert(bold(14.).family, fonts.families[&sans].clone());
    for (name, family, bytes) in [
        (
            "Onest",
            sans,
            include_bytes!("../assets/Onest-Regular.ttf").as_slice(),
        ),
        (
            "Onest SemiBold",
            bold(14.).family,
            include_bytes!("../assets/Onest-SemiBold.ttf").as_slice(),
        ),
        (
            "JetBrains Mono",
            FontFamily::Monospace,
            include_bytes!("../assets/JetBrainsMono-Regular.ttf").as_slice(),
        ),
    ] {
        fonts
            .font_data
            .insert(name.into(), FontData::from_static(bytes).into());
        fonts
            .families
            .get_mut(&family)
            .unwrap()
            .insert(0, name.into());
    }
    ctx.set_fonts(fonts);
    ctx.style_mut(|s| {
        s.text_styles
            .insert(TextStyle::Body, FontId::proportional(14.));
        s.text_styles.insert(TextStyle::Button, bold(14.));
        s.text_styles.insert(TextStyle::Heading, bold(28.));
        s.spacing.item_spacing = vec2(8., 7.);
        s.spacing.button_padding = vec2(12., 7.);
        s.spacing.interact_size.y = 32.;
        let v = &mut s.visuals;
        v.panel_fill = BG;
        v.window_fill = SIDE;
        v.extreme_bg_color = SIDE;
        v.faint_bg_color = SIDE;
        v.selection.bg_fill = Color32::from_rgb(55, 74, 95);
        v.widgets.noninteractive.bg_stroke = Stroke::new(1_f32, LINE);
        v.widgets.noninteractive.fg_stroke.color = TEXT;
        v.widgets.inactive.fg_stroke.color = TEXT;
        v.widgets.inactive.weak_bg_fill = ACTIVE;
        v.widgets.hovered.weak_bg_fill = LINE;
        v.widgets.hovered.bg_stroke.color = MUTED;
        v.widgets.active.fg_stroke.color = TEXT;
    });
}
fn primary(ui: &mut Ui, label: &str, enabled: bool) -> bool {
    ui.add_enabled(
        enabled,
        Button::new(RichText::new(label).color(BG))
            .fill(ACCENT)
            .min_size(vec2(112., 34.)),
    )
    .clicked()
}
fn caption(ui: &mut Ui, s: &str) {
    ui.label(RichText::new(s).size(12.).color(MUTED));
}
fn display(n: &str) -> &str {
    n.strip_suffix(SEP).unwrap_or(n)
}
impl App {
    pub fn draw(&mut self, ctx: &Context) {
        let busy = self.job.is_some();
        let mods = self.p.order.iter().filter(|n| !n.ends_with(SEP)).count();
        let host = if self.host {
            "Mod Organizer 2"
        } else {
            "Amethyst / Offline"
        };
        TopBottomPanel::top("navigation")
            .frame(
                Frame::new()
                    .fill(SIDE)
                    .inner_margin(Margin::symmetric(25, 15)),
            )
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    ui.image((self.logo.id(), vec2(36., 36.)));
                    ui.add_space(3.);
                    ui.label(RichText::new("AI Left Panel Sorter").font(bold(20.)));
                    ui.add_space(9.);
                    ui.colored_label(MUTED, "3.0");
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        for (i, s) in [(2, "Settings"), (1, "Sorting rules"), (0, "Mod order")] {
                            let on = self.page == i;
                            if ui
                                .add_enabled(
                                    !busy,
                                    Button::new(RichText::new(s).color(if on {
                                        ACCENT
                                    } else {
                                        TEXT
                                    }))
                                    .fill(if on {
                                        Color32::from_rgb(35, 54, 55)
                                    } else {
                                        Color32::TRANSPARENT
                                    })
                                    .stroke(Stroke::NONE),
                                )
                                .clicked()
                            {
                                self.page = i
                            }
                        }
                    });
                });
            });
        TopBottomPanel::bottom("footer")
            .frame(
                Frame::new()
                    .fill(BG)
                    .inner_margin(Margin::symmetric(24, 16)),
            )
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if self.page != 0 {
                            if primary(ui, "Save & return", true) {
                                self.page = 0;
                                self.message("Settings saved", false);
                                self.save()
                            }
                        } else if busy {
                            if ui.button("Cancel").clicked() {
                                if let Some((_, flag)) = self.job.take() {
                                    flag.store(true, Ordering::Relaxed)
                                }
                                self.message("Result discarded", false)
                            }
                            ui.spinner();
                        } else {
                            let dirty = self.proposal != self.p.order;
                            if dirty && primary(ui, "Apply order", true) {
                                self.write(false)
                            }
                            if if dirty {
                                ui.button("Analyze again").clicked()
                            } else {
                                primary(ui, "Analyze", true)
                            } {
                                self.analyze(ctx)
                            }
                            if dirty && ui.button("Reset").clicked() {
                                self.selected = None;
                                self.preview(Ok(self.p.order.clone()))
                            }
                        }
                        ui.with_layout(Layout::left_to_right(Align::Center), |ui| {
                            ui.add(
                                Label::new(RichText::new(&self.status).color(if self.error {
                                    Color32::from_rgb(255, 163, 148)
                                } else {
                                    MUTED
                                }))
                                .wrap(),
                            );
                        });
                    });
                });
            });
        let content = Frame::new()
            .fill(BG)
            .inner_margin(Margin::symmetric(26, 17));
        CentralPanel::default().frame(content).show(ctx, |ui| {
            if self.page == 0 {
                ui.horizontal(|ui| {
                    let name = self
                        .p
                        .path
                        .parent()
                        .unwrap()
                        .file_name()
                        .unwrap_or_default()
                        .to_string_lossy();
                    ui.add(
                        Label::new(
                            RichText::new(name.chars().take(30).collect::<String>())
                                .font(bold(24.)),
                        )
                        .truncate(),
                    )
                    .on_hover_text(self.p.path.display().to_string());
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if ui
                            .add_enabled(!busy, Button::new("Export preview"))
                            .clicked()
                        {
                            self.export()
                        }
                        if ui
                            .add_enabled(
                                !busy && self.p.backup().is_file(),
                                Button::new("Restore backup").frame(false),
                            )
                            .clicked()
                        {
                            self.write(true)
                        }
                    });
                });
                ui.horizontal(|ui| {
                    let stats = format!(
                        "{host}     /     {mods} mods     ·     {} separators     ·     {} pinned",
                        self.p.order.len() - mods,
                        self.locks().len()
                    );
                    ui.colored_label(MUTED, stats);
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        ui.colored_label(MUTED, ai::PRESETS[self.cfg.provider].0);
                    });
                });
                ui.add_space(12.);
            }
            match self.page {
                0 => self.table(ui),
                1 => {
                    ui.heading("Sorting rules");
                    ui.add_space(10.);
                    ui.label(
                        "Describe exceptions for the model. Pin rows to enforce exact positions.",
                    );
                    ui.add(
                        TextEdit::multiline(&mut self.cfg.rules)
                            .desired_width(f32::INFINITY)
                            .desired_rows(9)
                            .hint_text("Keep the road texture patch after both landscape packs."),
                    );
                    ui.checkbox(&mut self.cfg.keep, "Use existing separators only");
                    ui.add_space(10.);
                    ui.label(format!("{} manually pinned rows", self.cfg.locks.len()));
                    if ui
                        .add_enabled(!self.cfg.locks.is_empty(), Button::new("Clear manual pins"))
                        .clicked()
                        && confirm("Clear pins", "Remove all manual pins from this profile?")
                    {
                        self.cfg.locks.clear();
                        self.save()
                    }
                }
                _ => {
                    ScrollArea::vertical()
                        .show(ui, |ui| self.settings(ui))
                        .inner
                }
            }
        });
        if let Some((i, rename, mut name)) = self.edit.take() {
            let mut keep = true;
            let response = Modal::new(Id::new("separator")).show(ctx, |ui| {
                ui.set_width(360.);
                ui.heading(if rename {
                    "Rename separator"
                } else {
                    "Add separator"
                });
                ui.text_edit_singleline(&mut name);
                ui.horizontal(|ui| {
                    if primary(ui, "Save", profile::separator(&format!("{name}{SEP}"))) {
                        let mut next = self.proposal.clone();
                        if rename {
                            next.remove(i);
                        }
                        next.insert(i, format!("{name}{SEP}"));
                        self.preview(Ok(next));
                        keep = false
                    }
                    if ui.button("Cancel").clicked() {
                        keep = false
                    }
                });
            });
            if keep && !response.should_close() {
                self.edit = Some((i, rename, name))
            }
        }
    }
    fn settings(&mut self, ui: &mut Ui) {
        ui.heading("Settings");
        ui.add_space(8.);
        let c = &mut self.cfg;
        caption(ui, "PROVIDER");
        ComboBox::from_id_salt("provider")
            .width(300.)
            .selected_text(ai::PRESETS[c.provider].0)
            .show_ui(ui, |ui| {
                for (i, (name, _, model)) in ai::PRESETS.iter().enumerate() {
                    if ui.selectable_value(&mut c.provider, i, *name).changed() {
                        c.key.clear();
                        c.model = (*model).into()
                    }
                }
            });
        caption(ui, "MODEL");
        ui.add(TextEdit::singleline(&mut c.model).desired_width(460.));
        caption(ui, "CHAT COMPLETIONS ENDPOINT");
        if c.provider == 5 {
            if ui
                .add(TextEdit::singleline(&mut c.custom).desired_width(540.))
                .changed()
            {
                c.key.clear()
            }
        } else {
            ui.label(c.endpoint());
        }
        if !ai::url_ok(c.endpoint()) {
            ui.colored_label(
                Color32::LIGHT_RED,
                "Use HTTPS or a local HTTP endpoint without a query string.",
            );
        }
        caption(ui, "API KEY    /    SESSION ONLY");
        ui.add(
            TextEdit::singleline(&mut c.key)
                .password(true)
                .desired_width(460.)
                .hint_text("Optional for local servers"),
        );
        ui.horizontal(|ui| {
            ui.label("Timeout");
            ui.add(
                DragValue::new(&mut c.timeout)
                    .range(10..=3600)
                    .suffix(" sec"),
            );
        });
        ui.add_space(8.);
        ui.separator();
        ui.colored_label(MUTED,"Analyze sends mod names, pinned positions and rules to this endpoint. Manual editing stays local.");
        ui.colored_label(MUTED,"Settings and rules are stored in alps.json beside this profile. API keys are never saved.");
    }
    fn table(&mut self, ui: &mut Ui) {
        let busy = self.job.is_some();
        ui.horizontal(|ui| {
            ui.add(
                TextEdit::singleline(&mut self.query)
                    .desired_width((ui.available_width() - 355.).max(150.))
                    .margin(Margin::symmetric(10, 7))
                    .hint_text("Find a mod or separator"),
            );
            for (i, s) in ["All", "Changes", "Pinned", "Separators"]
                .iter()
                .enumerate()
            {
                ui.selectable_value(&mut self.filter, i, *s);
            }
        });
        ui.add_space(5.);
        let locks = self.locks();
        let q = self.query.to_lowercase();
        let list: Vec<_> = (0..self.proposal.len().max(self.p.order.len()))
            .filter(|&i| {
                let a = self.p.order.get(i).map_or("", String::as_str);
                let b = self.proposal.get(i).map_or("", String::as_str);
                (q.is_empty() || a.to_lowercase().contains(&q) || b.to_lowercase().contains(&q))
                    && match self.filter {
                        1 => a != b,
                        2 => locks.contains(a),
                        3 => a.ends_with(SEP) || b.ends_with(SEP),
                        _ => true,
                    }
            })
            .collect();
        if self
            .selected
            .is_some_and(|i| !list.contains(&i) || i >= self.proposal.len())
        {
            self.selected = None
        }
        let wide = ui.available_width() - 14.;
        let mid = (wide - 64.) * 0.5;
        let header = ui.allocate_space(vec2(wide, 22.)).1;
        for (x, s) in [(6., "#"), (54., "CURRENT ORDER"), (54. + mid, "PREVIEW")] {
            ui.painter().text(
                header.left_center() + vec2(x, 0.),
                Align2::LEFT_CENTER,
                s,
                FontId::proportional(12.),
                MUTED,
            );
        }
        ui.separator();
        ui.spacing_mut().item_spacing.y = 0.;
        if list.is_empty() {
            ui.label("No matching rows");
        }
        let h = ui.available_height() - 56.;
        ScrollArea::vertical()
            .max_height(h)
            .auto_shrink([false, false])
            .show_rows(ui, 34., list.len(), |ui, range| {
                for &i in &list[range] {
                    let (a, b) = (
                        self.p.order.get(i).map_or("", String::as_str),
                        self.proposal.get(i).map_or("", String::as_str),
                    );
                    let (rect, res) = ui.allocate_exact_size(vec2(wide, 34.), Sense::click());
                    if res.clicked() && !b.is_empty() {
                        self.selected = Some(i)
                    }
                    res.on_hover_text(format!("Current: {a}\nPreview: {b}"));
                    let p = ui.painter();
                    if self.selected == Some(i) {
                        p.rect_filled(rect, 2., ACTIVE);
                        p.rect_filled(Rect::from_min_size(rect.min, vec2(3., 34.)), 0., TEXT);
                    } else if a.ends_with(SEP) && a == b {
                        p.rect_filled(rect, 0., SIDE);
                    } else if ui.rect_contains_pointer(rect) {
                        p.rect_filled(rect, 2., SIDE);
                    }
                    p.hline(rect.x_range(), rect.bottom(), Stroke::new(1_f32, LINE));
                    p.text(
                        rect.left_center() + vec2(6., 0.),
                        Align2::LEFT_CENTER,
                        format!("{:02}", i + 1),
                        FontId::monospace(12.),
                        MUTED,
                    );
                    for (j, n) in [a, b].iter().copied().enumerate() {
                        let left = rect.left() + 54. + j as f32 * mid;
                        let sep = n.ends_with(SEP);
                        let changed = j == 1 && self.changes.contains(n);
                        let prefix = if sep {
                            "/"
                        } else if self.p.flags.get(n) == Some(&'-') {
                            "–"
                        } else if changed {
                            "›"
                        } else {
                            ""
                        };
                        let color = if changed {
                            ACCENT
                        } else if sep || self.p.flags.get(n) == Some(&'-') {
                            MUTED
                        } else {
                            TEXT
                        };
                        let painter = p.with_clip_rect(
                            Rect::from_min_size(pos2(left, rect.top()), vec2(mid - 8., 34.))
                                .intersect(ui.clip_rect()),
                        );
                        let c = pos2(left + 6., rect.center().y);
                        if locks.contains(n) {
                            let stroke = Stroke::new(1.3_f32, MUTED);
                            painter.circle_stroke(c - vec2(0., 2.), 3., stroke);
                            painter.rect_filled(
                                Rect::from_center_size(c + vec2(0., 2.), vec2(10., 7.)),
                                1.,
                                MUTED,
                            );
                        } else {
                            painter.text(c, Align2::CENTER_CENTER, prefix, bold(16.), color);
                        }
                        painter.text(
                            pos2(left + 21., rect.center().y),
                            Align2::LEFT_CENTER,
                            display(n),
                            if sep {
                                bold(14.)
                            } else {
                                FontId::proportional(14.)
                            },
                            color,
                        );
                    }
                }
            });
        ui.add_space(12.);
        ui.add_enabled_ui(!busy, |ui| {
            ui.horizontal(|ui| {
                let sel = self.selected;
                let i = sel.unwrap_or(self.proposal.len());
                let n = self.proposal.get(i).cloned().unwrap_or_default();
                let pinned = locks.contains(&n);
                if ui
                    .add_enabled(sel.is_some() && !pinned && i > 0, Button::new("Move up"))
                    .clicked()
                {
                    self.nudge(-1)
                }
                if ui
                    .add_enabled(
                        !pinned && i + 1 < self.proposal.len(),
                        Button::new("Move down"),
                    )
                    .clicked()
                {
                    self.nudge(1)
                }
                if ui
                    .add_enabled(
                        self.p.flags.contains_key(&n) && !self.p.protected(&n),
                        Button::new(if pinned { "Unpin" } else { "Pin" }),
                    )
                    .clicked()
                {
                    self.pin(n.clone(), !pinned)
                }
                if ui.button("Add separator").clicked() {
                    self.edit = Some((i, false, String::new()))
                }
                if n.ends_with(SEP) && !pinned {
                    if ui.button("Rename").clicked() {
                        self.edit = Some((i, true, display(&n).into()))
                    }
                    if ui.button("Remove").clicked() {
                        let mut next = self.proposal.clone();
                        next.remove(i);
                        self.preview(Ok(next));
                        self.selected = None
                    }
                }
            })
        });
    }
}
