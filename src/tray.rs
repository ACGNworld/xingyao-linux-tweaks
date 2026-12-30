use crate::control::*;
use anyhow::{Context, Result, bail};
use ksni::{blocking::TrayMethods, menu::*};
use std::{
    fs,
    io::{BufRead, BufReader},
    process::{Command, Stdio},
    sync::mpsc::{self, Sender},
    thread,
    time::{Duration, Instant},
};

#[derive(Clone)]
enum Event {
    Key(u16),
    SetProfile(usize),
    SetHz(u32),
    Charge(String),
    Delay(u64),
    PlanHz(bool, u32),
    PlanProfile(bool, usize),
    Toggle(&'static str),
    Quit,
}
struct Tray {
    tx: Sender<Event>,
    cfg: Config,
    ac: bool,
    state: State,
}
struct State {
    profile: String,
    ec: u8,
    hz: Option<u32>,
    limit: Option<u8>,
}
impl State {
    fn read() -> Self {
        Self {
            profile: profile().unwrap_or_else(|_| "未知".into()),
            ec: firmware_hint().unwrap_or(0),
            hz: hz().ok(),
            limit: cached_charge(),
        }
    }
}
type Item = ksni::MenuItem<Tray>;
fn action(text: &str, e: Event) -> Item {
    StandardItem {
        label: text.into(),
        activate: Box::new(move |t: &mut Tray| {
            let _ = t.tx.send(e.clone());
        }),
        ..Default::default()
    }
    .into()
}
fn submenu(text: &str, items: Vec<Item>) -> Item {
    SubMenu {
        label: text.into(),
        submenu: items,
        ..Default::default()
    }
    .into()
}
fn check(text: &str, checked: bool, e: Event) -> Item {
    CheckmarkItem {
        label: text.into(),
        checked,
        activate: Box::new(move |t: &mut Tray| {
            let _ = t.tx.send(e.clone());
        }),
        ..Default::default()
    }
    .into()
}
impl Tray {
    fn plan_menu(&self, ac: bool) -> Item {
        let plan = self.cfg.plan(ac);
        let mut items: Vec<_> = [60, 120]
            .into_iter()
            .map(|n| check(&format!("{n} Hz"), plan.hz == n, Event::PlanHz(ac, n)))
            .collect();
        items.push(Item::Separator);
        for (i, name) in LABELS.iter().enumerate() {
            items.push(check(
                name,
                plan.profile == PROFILES[i],
                Event::PlanProfile(ac, i),
            ));
        }
        let source = if ac { "插电" } else { "电池" };
        submenu(
            &format!("{source}方案：{} Hz · {}", plan.hz, label(&plan.profile)),
            items,
        )
    }
}
impl ksni::Tray for Tray {
    fn id(&self) -> String {
        "xingyao".into()
    }
    fn title(&self) -> String {
        "星耀控制".into()
    }
    fn icon_pixmap(&self) -> Vec<ksni::Icon> {
        macro_rules! icon {
            ($size:literal) => {
                ksni::Icon {
                    width: $size,
                    height: $size,
                    data: include_bytes!(concat!("../assets/", stringify!($size), ".argb"))
                        .to_vec(),
                }
            };
        }
        let mut icons = vec![
            icon!(16),
            icon!(22),
            icon!(24),
            icon!(32),
            icon!(48),
            icon!(64),
        ];
        if !self.ac {
            // Swap green and blue in ARGB: keep the white star, turn the sky green.
            for img in &mut icons {
                for px in img.data.as_chunks_mut::<4>().0 {
                    px.swap(2, 3);
                }
            }
        }
        icons
    }
    fn menu(&self) -> Vec<Item> {
        let mut charge = vec![
            action("查询当前上限", Event::Charge("status".into())),
            Item::Separator,
        ];
        for n in [60, 70, 80, 85, 90, 95] {
            charge.push(check(
                &format!("{n}%"),
                self.state.limit == Some(n),
                Event::Charge(n.to_string()),
            ));
        }
        charge.push(check(
            "关闭限充（充满）",
            self.state.limit == Some(0),
            Event::Charge("off".into()),
        ));
        let summary = format!(
            "{} · KDE {} · EC {} · {} Hz",
            if self.ac { "插电" } else { "电池" },
            label(&self.state.profile),
            mode_label(self.state.ec),
            self.state.hz.map(|n| n.to_string()).unwrap_or("?".into())
        );
        vec![
            StandardItem {
                label: summary,
                enabled: false,
                ..Default::default()
            }
            .into(),
            Item::Separator,
            submenu(
                "性能模式",
                LABELS
                    .iter()
                    .enumerate()
                    .map(|(i, n)| check(n, self.state.profile == PROFILES[i], Event::SetProfile(i)))
                    .collect(),
            ),
            submenu(
                "内屏刷新率",
                vec![
                    check("60 Hz", self.state.hz == Some(60), Event::SetHz(60)),
                    check("120 Hz", self.state.hz == Some(120), Event::SetHz(120)),
                ],
            ),
            submenu(
                &format!("充电上限：{}（最近回读）", charge_label(self.state.limit)),
                charge,
            ),
            Item::Separator,
            check("插拔电源自动切换", self.cfg.auto, Event::Toggle("auto")),
            self.plan_menu(true),
            self.plan_menu(false),
            submenu(
                &format!("切换延迟：{} 秒", self.cfg.delay),
                DELAYS
                    .into_iter()
                    .map(|n| check(&format!("{n} 秒"), self.cfg.delay == n, Event::Delay(n)))
                    .collect(),
            ),
            check(
                "EC ↔ KDE 双向联动（Fn+X）",
                self.cfg.sync,
                Event::Toggle("sync"),
            ),
            check("快捷键屏幕提示", self.cfg.osd, Event::Toggle("osd")),
            Item::Separator,
            action("退出星耀控制", Event::Quit),
        ]
    }
}

fn input_tag() -> Result<String> {
    let event = fs::canonicalize("/dev/input/by-path/platform-huawei-wmi-event")?;
    let path = fs::canonicalize(
        std::path::Path::new("/sys/class/input").join(event.file_name().context("event")?),
    )?;
    let input = path
        .parent()
        .and_then(|p| p.file_name())
        .context("input")?
        .to_string_lossy();
    Ok(format!("{input}: Unknown key pressed, code: 0x"))
}
fn parse(line: &str, tag: &str) -> Option<u16> {
    u16::from_str_radix(line.split_once(tag)?.1.trim(), 16).ok()
}
fn follow(mut send: impl FnMut(u16)) -> Result<()> {
    let tag = input_tag()?;
    let mut child = Command::new("/usr/bin/setpriv")
        .args([
            "--pdeathsig",
            "TERM",
            "/usr/bin/journalctl",
            "-k",
            "-b",
            "-n",
            "0",
            "-f",
            "-o",
            "cat",
            "--no-pager",
            "-g",
            &tag,
        ])
        .stdout(Stdio::piped())
        .spawn()?;
    for line in BufReader::new(child.stdout.take().unwrap()).lines() {
        if let Some(code) = parse(&line?, &tag) {
            send(code);
        }
    }
    bail!("日志监听退出：{}", child.wait()?)
}
pub fn monitor() -> Result<()> {
    println!("监听 {} …", input_tag()?);
    follow(|c| println!("0x{c:04x}"))
}
fn notice(msg: &str) {
    eprintln!("{msg}");
    let _ = run("notify-send", &["-a", "星耀控制", "星耀控制", msg]);
}
fn osd(icon: &str, msg: &str) {
    if run(
        "qdbus6",
        &[
            "org.kde.plasmashell",
            "/org/kde/osdService",
            "org.kde.osdService.showText",
            icon,
            msg,
        ],
    )
    .is_err()
    {
        notice(msg);
    }
}
fn key(c: u16, cfg: &Config) -> Result<()> {
    if (0x41..=0x43).contains(&c) && cfg.sync {
        // Ignore stale events after another hotkey or a concurrent profile change.
        let mode = ec_mode(0)?;
        if c != 0x40 + u16::from(mode) {
            return Ok(());
        }
        set_profile(PROFILES[usize::from(mode - 1)])?;
    }
    if !cfg.osd {
        return Ok(());
    }
    match c {
        0x20..=0x22 => {
            let n = (c - 0x20) * 50;
            if run(
                "qdbus6",
                &[
                    "org.kde.plasmashell",
                    "/org/kde/osdService",
                    "org.kde.osdService.keyboardBrightnessChanged",
                    &n.to_string(),
                ],
            )
            .is_err()
            {
                osd("input-keyboard", &format!("键盘背光 {n}%"));
            }
        }
        0x30 => osd("touchpad-disabled", "触控板已关闭"),
        0x31 => osd("touchpad-enabled", "触控板已开启"),
        0x50 => osd("input-keyboard", "Fn 锁已关闭"),
        0x51 => osd("input-keyboard", "Fn 锁已开启"),
        0x41 => osd("power-profile-power-saver", "办公模式"),
        0x42 => osd("power-profile-balanced", "均衡模式"),
        0x43 => osd("power-profile-performance", "性能模式"),
        0xa1 => {
            let muted = run("wpctl", &["get-volume", "@DEFAULT_AUDIO_SOURCE@"])?.contains("MUTED");
            osd(
                "audio-input-microphone",
                if muted {
                    "麦克风已静音"
                } else {
                    "麦克风已开启"
                },
            );
        }
        0xa0 => {
            let radios = run("rfkill", &["-n", "-o", "SOFT"])?;
            osd(
                "airplane-mode",
                if radios.is_empty() {
                    "飞行模式"
                } else if radios.lines().all(|s| s.trim() == "blocked") {
                    "飞行模式已开启"
                } else {
                    "飞行模式已关闭"
                },
            );
        }
        0xa2 => osd("video-display", &format!("{} Hz", hz()?)),
        _ => {}
    }
    Ok(())
}
fn apply(plan: &Plan, sync: bool) {
    for result in [linked_profile(&plan.profile, sync), refresh(plan.hz)] {
        if let Err(e) = result {
            notice(&format!("自动切换失败：{e:#}"));
        }
    }
}
fn handle(e: Event, cfg: &Config) -> Result<()> {
    let mut next = cfg.clone();
    match e {
        Event::SetProfile(i) => return linked_profile(PROFILES[i], cfg.sync),
        Event::SetHz(n) => return refresh(n),
        Event::Charge(v) => {
            thread::spawn(move || {
                let result = match v.as_str() {
                    "status" | "off" => charge(&[&v]),
                    _ => charge(&["set", &v]),
                };
                notice(&result.unwrap_or_else(|e| format!("{e:#}")));
            });
            return Ok(());
        }
        Event::Toggle("auto") => next.auto = !cfg.auto,
        Event::Delay(n) => next.delay = n,
        Event::Toggle("sync") => next.sync = !cfg.sync,
        Event::Toggle("osd") => next.osd = !cfg.osd,
        Event::PlanHz(ac, n) => if ac { &mut next.ac } else { &mut next.battery }.hz = n,
        Event::PlanProfile(ac, i) => {
            if ac { &mut next.ac } else { &mut next.battery }.profile = PROFILES[i].into()
        }
        _ => return Ok(()),
    }
    next.save()
}
fn firmware_hint() -> Option<u8> {
    fs::read_to_string("/sys/bus/platform/devices/INTC10D4:00/odvp0")
        .ok()?
        .trim()
        .parse::<u8>()
        .ok()
        .filter(|n| (1..=3).contains(n))
}
fn platform() -> Option<String> {
    fs::read_to_string("/sys/firmware/acpi/platform_profile").ok()
}
pub fn start() -> Result<()> {
    let lock = fs::File::create(
        std::path::PathBuf::from(std::env::var_os("XDG_RUNTIME_DIR").context("请在桌面会话运行")?)
            .join("xingyao.lock"),
    )?;
    lock.try_lock().context("星耀控制已启动")?;
    let (tx, rx) = mpsc::channel();
    let mut cfg = Config::load()?;
    let mut ac = online()?;
    let tray = Tray {
        tx: tx.clone(),
        cfg: cfg.clone(),
        ac,
        state: State::read(),
    }
    .spawn()?;
    thread::spawn(move || {
        loop {
            if let Err(e) = follow(|c| {
                let _ = tx.send(Event::Key(c));
            }) {
                eprintln!("{e}");
            }
            thread::sleep(Duration::from_secs(5));
        }
    });
    let mut due = Some(Instant::now() + Duration::from_secs(cfg.delay));
    let mut limit = cached_charge();
    let mut keys = std::collections::BTreeMap::new();
    let mut last = Instant::now();
    let mut prev_system = platform();
    let mut prev_ec = firmware_hint();
    let mut reconcile = cfg.sync;
    let mut last_profile = profile()?;
    loop {
        let mut update = false;
        let timeout = if keys.is_empty() {
            Duration::from_millis(500)
        } else {
            Duration::from_millis(150)
        };
        match rx.recv_timeout(timeout) {
            Ok(Event::Quit) => break,
            Ok(Event::Key(c)) => {
                // Coalesce intermediate states of one key, never unrelated keys.
                keys.insert(if c >= 0xa0 { c } else { c & 0xf0 }, (Instant::now(), c));
            }
            Ok(e) => {
                if matches!(e, Event::SetProfile(_) | Event::SetHz(_)) {
                    due = None;
                }
                if let Err(err) = handle(e, &cfg) {
                    notice(&format!("{err:#}"));
                }
                update = true;
            }
            Err(mpsc::RecvTimeoutError::Timeout) => {}
            Err(_) => break,
        }
        if let Ok(now) = online()
            && now != ac
        {
            ac = now;
            due = Some(Instant::now() + Duration::from_secs(cfg.delay));
            update = true;
        }
        if let Ok(new) = Config::load()
            && new != cfg
        {
            reconcile |= new.sync && !cfg.sync;
            if new.auto && (!cfg.auto || new.plan(ac) != cfg.plan(ac)) {
                due = Some(Instant::now());
            }
            cfg = new;
            update = true;
        }
        if due.is_some_and(|t| Instant::now() >= t) && online().ok() == Some(ac) {
            due = None;
            if cfg.auto {
                apply(cfg.plan(ac), cfg.sync);
                update = true;
            }
        }
        keys.retain(|_, (t, c)| {
            if t.elapsed() < Duration::from_millis(150) {
                return true;
            }
            if let Err(e) = key(*c, &cfg) {
                notice(&format!("{e:#}"));
            }
            update = true;
            false
        });
        // ODV0 mirrors FTVL on _Q16 and SPFM. Use changes as hints only;
        // read GPFM before acting and never continually reapply a failed request.
        let system = platform();
        let ec = firmware_hint();
        let periodic = last.elapsed() > Duration::from_secs(30);
        if due.is_none()
            && !keys.contains_key(&0x40)
            && (system != prev_system || ec != prev_ec || reconcile || periodic || update)
            && let Ok(current) = profile()
        {
            let changed = current != last_profile || ec != prev_ec || reconcile;
            if cfg.sync
                && changed
                && let Err(e) = sync_change(
                    &current,
                    ec != prev_ec && current == last_profile && !reconcile,
                )
            {
                notice(&format!("EC 联动失败：{e:#}"));
            }
            last_profile = if changed {
                profile().unwrap_or(current)
            } else {
                current
            };
            update |= changed;
            prev_ec = firmware_hint();
            prev_system = system;
            reconcile = false;
        }
        let new_limit = cached_charge();
        if update || periodic || new_limit != limit {
            limit = new_limit;
            let state = State::read();
            tray.update(|t| {
                t.ac = ac;
                t.cfg = cfg.clone();
                t.state = state;
            });
            last = Instant::now();
        }
    }
    tray.shutdown().wait();
    Ok(())
}

fn sync_change(current: &str, from_ec: bool) -> Result<()> {
    let target = mode_id(current)?;
    let actual = ec_mode(0)?;
    if actual != target {
        if from_ec {
            set_profile(PROFILES[usize::from(actual - 1)])?;
        } else if profile()? == current {
            ec_mode(target)?;
        }
    }
    Ok(())
}

#[test]
fn events() {
    let tag = "input4: Unknown key pressed, code: 0x";
    assert_eq!(parse(&format!("input {tag}0042"), tag), Some(0x42));
    assert_eq!(
        parse("input input3: Unknown key pressed, code: 0x0042", tag),
        None
    );
}
