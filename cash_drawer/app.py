import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk, GLib, Gdk, Pango
import serial
import serial.tools.list_ports
import threading
import time
import signal
import os
import sys

# Fixed port
PORT = '/dev/ttyUSB0'  # Change this to your actual port
BAUD_RATE = 9600

class CashDrawerGUI:
    def __init__(self):
        # Create system tray icon
        self.create_tray_icon()
        
        # Create the main window
        self.create_main_window()
        
        # Serial connection state
        self.serial_connection = None
        self.connection_thread = None
        self.monitoring_running = True
        self.is_connected = False
        
        # Start monitoring thread (checks connection status without sending commands)
        self.monitoring_thread = threading.Thread(target=self.monitor_connection, daemon=True)
        self.monitoring_thread.start()
        
        # Handle Ctrl+C gracefully
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        
        # Show window initially
        self.window.show_all()
    
    def create_tray_icon(self):
        """Create system tray icon"""
        self.tray_icon = Gtk.StatusIcon()
        self.tray_icon.set_from_icon_name("computer")
        self.tray_icon.set_tooltip_text("Cash Drawer Controller - Disconnected")
        self.tray_icon.set_visible(True)
        
        # Create tray menu
        self.tray_menu = Gtk.Menu()
        
        # Show/Hide menu item
        self.show_hide_item = Gtk.MenuItem(label="Hide Window")
        self.show_hide_item.connect("activate", self.toggle_window)
        self.tray_menu.append(self.show_hide_item)
        
        # Separator
        separator = Gtk.SeparatorMenuItem()
        self.tray_menu.append(separator)
        
        # Status item
        self.status_item = Gtk.MenuItem(label="Status: Disconnected")
        self.status_item.set_sensitive(False)
        self.tray_menu.append(self.status_item)
        
        # Separator
        separator2 = Gtk.SeparatorMenuItem()
        self.tray_menu.append(separator2)
        
        # Quit item
        quit_item = Gtk.MenuItem(label="Quit")
        quit_item.connect("activate", self.on_quit)
        self.tray_menu.append(quit_item)
        
        self.tray_menu.show_all()
        
        # Connect tray icon signals
        self.tray_icon.connect("popup-menu", self.on_tray_popup)
        self.tray_icon.connect("activate", self.on_tray_activate)
    
    def on_tray_popup(self, icon, button, time):
        """Show tray menu on right-click"""
        self.tray_menu.popup(None, None, None, None, button, time)
    
    def on_tray_activate(self, icon):
        """Toggle window on left-click"""
        self.toggle_window(None)
    
    def toggle_window(self, widget):
        """Show or hide the main window"""
        if self.window.get_visible():
            self.window.hide()
            self.show_hide_item.set_label("Show Window")
        else:
            self.window.show_all()
            self.window.present()
            self.show_hide_item.set_label("Hide Window")
    
    def update_tray_icon(self, connected=False):
        """Update tray icon based on connection status"""
        if connected:
            self.tray_icon.set_from_icon_name("network-idle")
            self.tray_icon.set_tooltip_text("Cash Drawer Controller - Connected ✅")
            self.status_item.set_label("Status: Connected ✅")
        else:
            self.tray_icon.set_from_icon_name("network-error")
            self.tray_icon.set_tooltip_text("Cash Drawer Controller - Disconnected 🔴")
            self.status_item.set_label("Status: Disconnected 🔴")
    
    def create_main_window(self):
        """Create the main GUI window"""
        self.window = Gtk.Window(title="Cash Drawer Controller")
        self.window.set_default_size(550, 500)
        self.window.set_border_width(10)
        self.window.set_position(Gtk.WindowPosition.CENTER)
        self.window.connect("destroy", self.on_quit)
        self.window.connect("delete-event", self.on_window_delete)
        
        # Main vertical box
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.window.add(main_box)
        
        # Title
        title_label = Gtk.Label()
        title_label.set_markup("<b><span size='x-large'>Cash Drawer Controller</span></b>")
        title_label.set_halign(Gtk.Align.CENTER)
        main_box.pack_start(title_label, False, False, 0)
        
        # Port Information Frame
        port_frame = Gtk.Frame(label="Port Configuration")
        port_frame.set_label_align(0.05, 0.5)
        port_frame.set_margin_top(10)
        main_box.pack_start(port_frame, False, False, 0)
        
        port_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        port_box.set_margin_top(10)
        port_box.set_margin_bottom(10)
        port_box.set_margin_start(10)
        port_box.set_margin_end(10)
        port_frame.add(port_box)
        
        port_label = Gtk.Label(label="Fixed Port:")
        port_label.set_size_request(80, -1)
        
        self.port_display = Gtk.Label()
        self.port_display.set_markup(f"<b>{PORT}</b>")
        self.port_display.set_halign(Gtk.Align.START)
        
        port_box.pack_start(port_label, False, False, 0)
        port_box.pack_start(self.port_display, False, False, 0)
        
        # Big status indicator panel
        status_panel = Gtk.Frame()
        status_panel.set_shadow_type(Gtk.ShadowType.IN)
        status_panel.set_margin_top(20)
        status_panel.set_margin_bottom(20)
        main_box.pack_start(status_panel, False, False, 0)
        
        status_panel_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=15)
        status_panel_box.set_margin_top(30)
        status_panel_box.set_margin_bottom(30)
        status_panel_box.set_margin_start(30)
        status_panel_box.set_margin_end(30)
        status_panel.add(status_panel_box)
        
        # Big status icon (changes dynamically)
        self.big_status_icon = Gtk.Label()
        self.big_status_icon.set_markup("<span size='xx-large'>🔴</span>")
        self.big_status_icon.set_halign(Gtk.Align.CENTER)
        status_panel_box.pack_start(self.big_status_icon, False, False, 0)
        
        # Big status text (changes dynamically)
        self.big_status_text = Gtk.Label()
        self.big_status_text.set_markup("<b><span size='x-large'>DISCONNECTED</span></b>")
        self.big_status_text.set_halign(Gtk.Align.CENTER)
        status_panel_box.pack_start(self.big_status_text, False, False, 0)
        
        # Connection details (changes dynamically)
        self.connection_details = Gtk.Label()
        self.connection_details.set_markup("<small>No connection</small>")
        self.connection_details.set_halign(Gtk.Align.CENTER)
        status_panel_box.pack_start(self.connection_details, False, False, 0)
        
        # Status indicator
        self.status_indicator = Gtk.Label()
        self.status_indicator.set_markup("<small>🟢 Monitoring connection status...</small>")
        self.status_indicator.set_halign(Gtk.Align.CENTER)
        self.status_indicator.set_margin_top(10)
        main_box.pack_start(self.status_indicator, False, False, 0)
        
        # Open Drawer Button (ONLY opens when clicked)
        self.test_button = Gtk.Button(label="OPEN CASH DRAWER")
        self.test_button.set_size_request(200, 60)
        self.test_button.set_sensitive(False)
        self.test_button.connect("clicked", self.on_test_clicked)
        
        # Style the button
        self.test_button.get_style_context().add_class("suggested-action")
        
        # Center the button
        button_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        button_box.set_halign(Gtk.Align.CENTER)
        button_box.set_margin_top(20)
        button_box.set_margin_bottom(20)
        button_box.pack_start(self.test_button, False, False, 0)
        main_box.pack_start(button_box, False, False, 0)
        
        # Help text
        help_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        help_box.set_halign(Gtk.Align.CENTER)
        help_box.set_margin_top(10)
        
        help_label = Gtk.Label()
        help_label.set_markup("<small>💡 Connection status updates automatically | Drawer opens ONLY when you click the button</small>")
        help_box.pack_start(help_label, False, False, 0)
        main_box.pack_start(help_box, False, False, 0)
        
        # Activity Log
        log_frame = Gtk.Frame(label="Activity Log")
        log_frame.set_label_align(0.05, 0.5)
        log_frame.set_margin_top(10)
        main_box.pack_start(log_frame, True, True, 0)
        
        scrolled_window = Gtk.ScrolledWindow()
        scrolled_window.set_hexpand(True)
        scrolled_window.set_vexpand(True)
        
        self.log_textview = Gtk.TextView()
        self.log_textview.set_editable(False)
        self.log_textview.set_wrap_mode(Gtk.WrapMode.WORD)
        self.log_textview.set_cursor_visible(False)
        
        # Set monospace font for log
        font_desc = Pango.FontDescription("Monospace 9")
        self.log_textview.modify_font(font_desc)
        
        scrolled_window.add(self.log_textview)
        log_frame.add(scrolled_window)
    
    def update_status_display(self, connected=False, error=False, message=""):
        """Update the big visual status panel (thread-safe)"""
        GLib.idle_add(self._update_status_display_ui, connected, error, message)
        GLib.idle_add(self.update_tray_icon, connected)
    
    def _update_status_display_ui(self, connected, error, message):
        """Update UI elements from main thread"""
        if connected:
            self.big_status_icon.set_markup("<span size='xx-large'>✅</span>")
            self.big_status_text.set_markup("<b><span size='x-large' foreground='green'>CONNECTED</span></b>")
            self.status_indicator.set_markup("<small>🟢 Connected - Ready to open drawer</small>")
            self.test_button.set_sensitive(True)
        elif error:
            self.big_status_icon.set_markup("<span size='xx-large'>⚠️</span>")
            self.big_status_text.set_markup("<b><span size='x-large' foreground='orange'>ERROR</span></b>")
            self.status_indicator.set_markup("<small>🔴 Connection error - Check port</small>")
            self.test_button.set_sensitive(False)
        else:
            self.big_status_icon.set_markup("<span size='xx-large'>🔴</span>")
            self.big_status_text.set_markup("<b><span size='x-large' foreground='red'>DISCONNECTED</span></b>")
            self.status_indicator.set_markup("<small>🟡 Disconnected - Waiting for device</small>")
            self.test_button.set_sensitive(False)
        
        if message:
            self.connection_details.set_markup(f"<small>{message}</small>")
    
    def add_log_entry(self, message, log_type="info"):
        """Add entry to activity log"""
        timestamp = time.strftime("%H:%M:%S")
        
        # Append to text view
        buffer = self.log_textview.get_buffer()
        end_iter = buffer.get_end_iter()
        buffer.insert(end_iter, f"[{timestamp}] {message}\n")
        
        # Auto-scroll to bottom
        mark = buffer.create_mark("end", buffer.get_end_iter(), False)
        self.log_textview.scroll_to_mark(mark, 0.0, True, 0.0, 1.0)
    
    def monitor_connection(self):
        """Continuously monitor connection status WITHOUT sending any commands to drawer"""
        last_status = False
        
        while self.monitoring_running:
            try:
                # Just check if port exists and is accessible - NO write commands!
                try:
                    # Only try to open the port, don't send any data
                    test_ser = serial.Serial(
                        port=PORT,
                        baudrate=BAUD_RATE,
                        timeout=0.1
                    )
                    # Close immediately without sending any commands
                    test_ser.close()
                    
                    # Port is accessible
                    if not last_status:
                        # Just got connected
                        self.update_status_display(connected=True, message=f"Connected to {PORT}")
                        self.add_log_entry(f"✅ Cash drawer connected on {PORT}", "success")
                        last_status = True
                        self.is_connected = True
                        
                        # Open the actual connection for drawer opening (but don't send anything)
                        if self.serial_connection:
                            try:
                                self.serial_connection.close()
                            except:
                                pass
                        self.serial_connection = serial.Serial(
                            port=PORT,
                            baudrate=BAUD_RATE,
                            timeout=1
                        )
                    
                except serial.SerialException as e:
                    # Connection failed
                    if last_status:
                        # Just got disconnected
                        self.update_status_display(connected=False, message=f"Disconnected from {PORT}")
                        self.add_log_entry(f"🔴 Cash drawer disconnected from {PORT}", "warning")
                        last_status = False
                        self.is_connected = False
                        
                        # Close connection if open
                        if self.serial_connection:
                            try:
                                self.serial_connection.close()
                            except:
                                pass
                            self.serial_connection = None
                    elif "No such file" in str(e):
                        if not last_status:
                            self.update_status_display(connected=False, message=f"Port {PORT} not found")
                    elif "Permission denied" in str(e):
                        self.update_status_display(error=True, message=f"Permission denied on {PORT}")
                        self.add_log_entry(f"Permission denied on {PORT} - Run: sudo usermod -a -G dialout $USER", "error")
                        last_status = False
                    else:
                        if not last_status:
                            self.update_status_display(connected=False, message=f"Waiting for {PORT}")
                
                # Wait before next check (1 second)
                time.sleep(1)
                
            except Exception as e:
                self.add_log_entry(f"Monitor error: {e}", "error")
                time.sleep(2)
    
    def on_test_clicked(self, widget):
        """ONLY opens the cash drawer when button is clicked - NO auto opening"""
        if not self.serial_connection or not self.serial_connection.is_open:
            self.update_status_display(error=True, message="Not connected - Cannot open drawer")
            self.add_log_entry("Cannot open drawer - Not connected", "error")
            return
        
        # Disable button during operation
        self.test_button.set_sensitive(False)
        self.update_status_display(connected=True, message="Opening drawer...")
        
        def open_drawer():
            try:
                # Send ONLY ONE trigger signal to open drawer
                self.serial_connection.write(b'A')
                self.serial_connection.flush()
                
                # Show success
                GLib.idle_add(self.show_popup, "Success", "✅ Cash drawer opened successfully!")
                GLib.idle_add(self.update_status_display, True, False, "Drawer opened!")
                GLib.idle_add(self.add_log_entry, "💰 Cash drawer opened (manual button click)", "success")
                
                # Reset status after 2 seconds
                time.sleep(2)
                GLib.idle_add(self.update_status_display, True, False, f"Connected to {PORT} - Ready")
                
            except Exception as e:
                GLib.idle_add(self.show_popup, "Error", f"Failed to open drawer: {e}")
                GLib.idle_add(self.update_status_display, False, True, f"Error: {e}")
                GLib.idle_add(self.add_log_entry, f"Failed to open drawer: {e}", "error")
            
            finally:
                GLib.idle_add(self.test_button.set_sensitive, True)
        
        # Run in thread to avoid freezing GUI
        threading.Thread(target=open_drawer, daemon=True).start()
    
    def on_window_delete(self, widget, event):
        """Hide window on close instead of quitting"""
        self.window.hide()
        self.show_hide_item.set_label("Show Window")
        return True  # Prevent destruction
    
    def on_quit(self, widget):
        """Quit the application"""
        self.monitoring_running = False
        
        if self.serial_connection and self.serial_connection.is_open:
            try:
                self.serial_connection.close()
            except:
                pass
        
        Gtk.main_quit()
    
    def show_popup(self, title, message):
        """Show a popup dialog"""
        dialog = Gtk.MessageDialog(
            transient_for=self.window,
            flags=0,
            message_type=Gtk.MessageType.INFO if "Success" in title else Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.OK,
            text=title
        )
        dialog.format_secondary_text(message)
        dialog.run()
        dialog.destroy()

if __name__ == "__main__":
    # Run the GUI
    win = CashDrawerGUI()
    Gtk.main()
