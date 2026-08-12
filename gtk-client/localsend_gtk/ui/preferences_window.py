from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, Gtk

from ..constants import DEFAULT_PORT, PROTOCOL_HTTP, PROTOCOL_HTTPS
from ..storage import autostart
from ..storage.settings import Settings
from ..transfer.manager import TransferManager

_DEVICE_TYPES = ["desktop", "mobile", "server", "headless"]
_DEVICE_TYPE_LABELS = ["Asztali gép", "Mobil", "Szerver", "Fejetlen (headless)"]

_THEMES = ["system", "light", "dark"]
_THEME_LABELS = ["Rendszer", "Világos", "Sötét"]

_PROTOCOLS = [PROTOCOL_HTTPS, PROTOCOL_HTTP]
_PROTOCOL_LABELS = ["HTTPS (ajánlott)", "HTTP"]


def open_preferences(parent: Gtk.Widget, settings: Settings, manager: TransferManager, app: Adw.Application) -> None:
    dialog = Adw.PreferencesDialog()
    dialog.set_content_width(560)
    dialog.set_content_height(620)

    dialog.add(_general_page(settings))
    dialog.add(_network_page(settings, manager, dialog))
    dialog.add(_receiving_page(settings, dialog))
    dialog.add(_startup_page(settings, app))

    dialog.present(parent)


def _general_page(settings: Settings) -> Adw.PreferencesPage:
    page = Adw.PreferencesPage(title="Általános", icon_name="preferences-system-symbolic")
    group = Adw.PreferencesGroup(title="Ez az eszköz")

    alias_row = Adw.EntryRow(title="Megjelenített név (alias)")
    alias_row.set_text(settings.alias)

    def on_alias_changed(row: Adw.EntryRow) -> None:
        settings.alias = row.get_text().strip() or settings.alias
        settings.save()

    alias_row.connect("notify::text", lambda row, _p: on_alias_changed(row))
    group.add(alias_row)

    type_row = Adw.ComboRow(title="Eszköztípus")
    type_row.set_model(Gtk.StringList.new(_DEVICE_TYPE_LABELS))
    try:
        type_row.set_selected(_DEVICE_TYPES.index(settings.device_type))
    except ValueError:
        type_row.set_selected(0)

    def on_type_changed(row: Adw.ComboRow, _param) -> None:
        settings.device_type = _DEVICE_TYPES[row.get_selected()]
        settings.save()

    type_row.connect("notify::selected", on_type_changed)
    group.add(type_row)

    theme_row = Adw.ComboRow(title="Megjelenés")
    theme_row.set_model(Gtk.StringList.new(_THEME_LABELS))
    theme_row.set_selected(_THEMES.index(settings.theme) if settings.theme in _THEMES else 0)

    def on_theme_changed(row: Adw.ComboRow, _param) -> None:
        settings.theme = _THEMES[row.get_selected()]
        settings.save()
        mapping = {
            "system": Adw.ColorScheme.DEFAULT,
            "light": Adw.ColorScheme.FORCE_LIGHT,
            "dark": Adw.ColorScheme.FORCE_DARK,
        }
        Adw.StyleManager.get_default().set_color_scheme(mapping[settings.theme])

    theme_row.connect("notify::selected", on_theme_changed)
    group.add(theme_row)

    page.add(group)
    return page


def _network_page(settings: Settings, manager: TransferManager, dialog: Adw.PreferencesDialog) -> Adw.PreferencesPage:
    page = Adw.PreferencesPage(title="Hálózat", icon_name="network-workgroup-symbolic")
    group = Adw.PreferencesGroup(
        title="Kapcsolat",
        description="A port vagy a protokoll módosítása újraindítja a beépített szervert.",
    )

    protocol_row = Adw.ComboRow(title="Protokoll")
    protocol_row.set_model(Gtk.StringList.new(_PROTOCOL_LABELS))
    protocol_row.set_selected(_PROTOCOLS.index(settings.protocol) if settings.protocol in _PROTOCOLS else 0)

    port_row = Adw.SpinRow.new_with_range(1024, 65535, 1)
    port_row.set_title("Port")
    port_row.set_value(settings.port)

    def apply_network_change(*_args) -> None:
        settings.protocol = _PROTOCOLS[protocol_row.get_selected()]
        settings.port = int(port_row.get_value())
        settings.save()
        manager.restart_networking()

    protocol_row.connect("notify::selected", apply_network_change)
    port_row.connect("notify::value", apply_network_change)

    group.add(protocol_row)
    group.add(port_row)
    page.add(group)
    return page


def _receiving_page(settings: Settings, dialog: Adw.PreferencesDialog) -> Adw.PreferencesPage:
    page = Adw.PreferencesPage(title="Fogadás", icon_name="folder-download-symbolic")
    group = Adw.PreferencesGroup(title="Beérkező fájlok")

    folder_row = Adw.ActionRow(title="Mentési hely")
    folder_row.set_subtitle(settings.save_directory)
    choose_button = Gtk.Button(label="Módosítás")
    choose_button.set_valign(Gtk.Align.CENTER)

    def on_choose_folder(_button: Gtk.Button) -> None:
        file_dialog = Gtk.FileDialog()
        file_dialog.set_initial_folder(Gio.File.new_for_path(settings.save_directory))

        def on_folder_selected(source: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
            try:
                folder = source.select_folder_finish(result)
            except Exception:
                return
            if folder:
                settings.save_directory = folder.get_path()
                settings.save()
                folder_row.set_subtitle(settings.save_directory)

        file_dialog.select_folder(dialog.get_root(), None, on_folder_selected)

    choose_button.connect("clicked", on_choose_folder)
    folder_row.add_suffix(choose_button)
    group.add(folder_row)

    quick_save_row = Adw.SwitchRow(
        title="Gyors mentés",
        subtitle="Beérkező fájlok automatikus elfogadása jóváhagyás nélkül",
    )
    quick_save_row.set_active(settings.quick_save)

    def on_quick_save_changed(row: Adw.SwitchRow, _param) -> None:
        settings.quick_save = row.get_active()
        settings.save()

    quick_save_row.connect("notify::active", on_quick_save_changed)
    group.add(quick_save_row)

    pin_row = Adw.PasswordEntryRow(title="PIN kód (opcionális)")
    pin_row.set_text(settings.pin or "")

    def on_pin_changed(row: Adw.PasswordEntryRow, _param) -> None:
        text = row.get_text().strip()
        settings.pin = text or None
        settings.save()

    pin_row.connect("notify::text", on_pin_changed)
    group.add(pin_row)

    page.add(group)
    return page


def _startup_page(settings: Settings, app: Adw.Application) -> Adw.PreferencesPage:
    page = Adw.PreferencesPage(title="Indítás", icon_name="system-run-symbolic")
    group = Adw.PreferencesGroup(
        title="Tálca és háttérben futás",
        description=(
            "A tálcaikon megjelenítéséhez szükséges: gir1.2-ayatanaappindicator3-0.1 "
            "és gir1.2-gtk-3.0."
        ),
    )

    background_row = Adw.SwitchRow(
        title="Futtatás a tálcán",
        subtitle="Bezáráskor az ablak csak elrejtőzik, az app a tálcaikonról nyitható vissza",
    )
    background_row.set_active(settings.minimize_to_background)

    autostart_row = Adw.SwitchRow(
        title="Indítás a rendszerrel",
        subtitle="Bejelentkezéskor automatikusan elindul, rejtve (tálcára)",
    )
    autostart_row.set_active(autostart.is_enabled())
    autostart_row.set_sensitive(settings.minimize_to_background)

    def on_background_changed(row: Adw.SwitchRow, _param) -> None:
        settings.minimize_to_background = row.get_active()
        settings.save()
        app.apply_background_mode()
        autostart_row.set_sensitive(settings.minimize_to_background)
        if not settings.minimize_to_background and autostart_row.get_active():
            autostart_row.set_active(False)

    background_row.connect("notify::active", on_background_changed)
    group.add(background_row)

    def on_autostart_changed(row: Adw.SwitchRow, _param) -> None:
        if row.get_active():
            autostart.enable()
        else:
            autostart.disable()
        settings.launch_at_startup = row.get_active()
        settings.save()

    autostart_row.connect("notify::active", on_autostart_changed)
    group.add(autostart_row)

    page.add(group)
    return page
