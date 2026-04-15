#!/usr/bin/env python3
"""
Printer Auto Setup - Enhanced Service with Full Functionality
FIXED VERSION - All features working with proper display detection
"""

import subprocess
import os
import re
import time
import threading
import traceback
import sys
import signal
import tempfile
import fcntl
import atexit
import pwd
import socket
import base64
from pathlib import Path

# Import GTK at the top
import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk, GLib

# -----------------------------
# Configuration
# -----------------------------
PREDEFINED_DRIVERS = {
    "80Series2": "rongta/Printer80.ppd",
    "80Series": "rongta/Printer80.ppd",
    "L3250": "lsb/usr/epson-inkjet-printer-escpr/Epson/Epson-L3250_Series-epson-inkjet-printer-escpr.ppd.gz",
    "TM-T20II": "POS-80.ppd",
}

SCAN_INTERVAL = 3

# Lock directory for single instance
LOCK_DIR = Path(tempfile.gettempdir()) / "printer_autosetup"
LOCK_DIR.mkdir(parents=True, exist_ok=True)
APP_LOCK_FILE = LOCK_DIR / "app.lock"

# -----------------------------
# Debug Helper
# -----------------------------
def debug_log(message):
    timestamp = time.strftime('%H:%M:%S')
    print(f"[{timestamp}] {message}", flush=True)

# -----------------------------
# Lock Management
# -----------------------------
def acquire_lock(lock_file, timeout=2):
    """Acquire a lock file"""
    try:
        fd = open(lock_file, 'w')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fd.write(str(os.getpid()))
            fd.flush()
            return fd
        except (IOError, OSError):
            fd.close()
            return None
    except Exception as e:
        debug_log(f"Error acquiring lock: {e}")
        return None

def release_lock(fd, lock_file):
    """Release lock file"""
    try:
        fcntl.flock(fd, fcntl.LOCK_UN)
        fd.close()
    except:
        pass
    try:
        if lock_file.exists():
            lock_file.unlink()
    except:
        pass

# -----------------------------
# Safe Subprocess Call
# -----------------------------
def safe_subprocess_run(cmd, timeout=10):
    """Run subprocess with timeout to prevent hanging"""
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout
        )
        return result
    except subprocess.TimeoutExpired:
        debug_log(f"Command timed out after {timeout}s: {' '.join(cmd)}")
        return None
    except Exception as e:
        debug_log(f"Command failed: {e}")
        return None

# -----------------------------
# Active Display Detection for Sudo/Root
# -----------------------------
def get_real_user():
    """Get the real logged-in user (not root)"""
    try:
        sudo_user = os.environ.get('SUDO_USER')
        if sudo_user:
            return sudo_user
        
        pkexec_uid = os.environ.get('PKEXEC_UID')
        if pkexec_uid:
            try:
                user = pwd.getpwuid(int(pkexec_uid)).pw_name
                return user
            except:
                pass
        
        result = safe_subprocess_run(["loginctl", "list-sessions", "--no-legend"], timeout=5)
        if result and result.returncode == 0:
            for line in result.stdout.splitlines():
                parts = line.split()
                if len(parts) >= 3:
                    user = parts[1]
                    seat = parts[2] if len(parts) > 2 else ""
                    if user != 'root' and seat:
                        return user
        
        result = safe_subprocess_run(["who", "-u"], timeout=5)
        if result and result.returncode == 0:
            for line in result.stdout.splitlines():
                parts = line.split()
                if len(parts) >= 1:
                    user = parts[0]
                    if user != 'root':
                        return user
        
        users = []
        for user in pwd.getpwall():
            if user.pw_uid >= 1000 and user.pw_uid < 65534:
                users.append((user.pw_uid, user.pw_name))
        if users:
            users.sort(reverse=True)
            return users[0][1]
        
        return None
    except Exception as e:
        debug_log(f"Error getting real user: {e}")
        return None

def get_user_display(username):
    """Get the display for a specific user"""
    try:
        result = safe_subprocess_run(["pgrep", "-u", username], timeout=5)
        if result and result.returncode == 0:
            for pid in result.stdout.splitlines():
                pid = pid.strip()
                if pid.isdigit():
                    try:
                        env_file = f'/proc/{pid}/environ'
                        if os.path.exists(env_file):
                            with open(env_file, 'rb') as f:
                                content = f.read()
                                for item in content.split(b'\x00'):
                                    if item.startswith(b'DISPLAY='):
                                        display = item.decode().split('=')[1]
                                        if display and display.startswith(':'):
                                            return display, 'x11'
                                    elif item.startswith(b'WAYLAND_DISPLAY='):
                                        display = item.decode().split('=')[1]
                                        if display:
                                            return display, 'wayland'
                    except:
                        continue
    except:
        pass
    
    return ':0', 'x11'

def get_active_display():
    """Detect the active display that the real user is using"""
    real_user = get_real_user()
    if real_user and str(real_user).isdigit():
        try:
            real_user = pwd.getpwuid(int(real_user)).pw_name
        except:
            pass
    
    if real_user:
        display, display_type = get_user_display(real_user)
        if display:
            return display, display_type, real_user
    
    return ':0', 'x11', None

# -----------------------------
# Get USB Printers
# -----------------------------
_last_scan_time = 0
_last_scan_result = []

def get_usb_printers(force_refresh=False):
    """Get list of connected USB printer models with caching"""
    global _last_scan_time, _last_scan_result
    
    current_time = time.time()
    if not force_refresh and (current_time - _last_scan_time) < 2:
        return _last_scan_result
    
    printers = []
    
    try:
        result = safe_subprocess_run(["lpinfo", "-v"], timeout=30)
        
        if result and result.returncode == 0:
            for line in result.stdout.splitlines():
                if "usb://" in line:
                    patterns = [
                        r'usb://[^/]+/([^?]+)',
                        r'usb:///+([^?]+)',
                        r'usb://([^/\?]+)'
                    ]
                    
                    for pattern in patterns:
                        match = re.search(pattern, line)
                        if match:
                            model = match.group(1).strip('/')
                            if model and len(model) > 0 and model not in printers:
                                printers.append(model)
                            break
        
        _last_scan_time = current_time
        _last_scan_result = printers
        
    except Exception as e:
        debug_log(f"Error detecting USB printers: {e}")
    
    return printers

# -----------------------------
# Check if printer exists in CUPS
# -----------------------------
def printer_exists_in_cups(printer_name):
    """Check if printer exists in CUPS"""
    try:
        result = safe_subprocess_run(["lpstat", "-p", printer_name], timeout=5)
        return result is not None and result.returncode == 0
    except:
        return False

# -----------------------------
# Get USB URI for printer
# -----------------------------
def get_usb_uri_for_printer(model=None):
    """Get USB URI for the connected printer"""
    debug_log(f"Getting USB URI for model: {model}")
    
    try:
        for attempt in range(3):
            result = safe_subprocess_run(["lpinfo", "-v"], timeout=20)
            
            if not result or result.returncode != 0:
                debug_log(f"lpinfo failed on attempt {attempt + 1}")
                time.sleep(1)
                continue
            
            usb_uris = []
            for line in result.stdout.splitlines():
                if "usb://" in line:
                    parts = line.split()
                    for part in parts:
                        if part.startswith("usb://"):
                            usb_uris.append(part.strip())
                            break
            
            if not usb_uris:
                debug_log(f"No USB URIs found on attempt {attempt + 1}")
                time.sleep(1)
                continue
            
            if model:
                model_lower = model.lower()
                for uri in usb_uris:
                    uri_model = uri.replace("usb://", "").split("/")[-1].split("?")[0]
                    if model_lower in uri_model.lower() and "serial" in uri_model.lower():
                        debug_log(f"Matched URI for model '{model}': {uri}")
                        return uri

            
            debug_log(f"Returning first USB URI: {usb_uris[0]}")
            return usb_uris[0]
        
        return None
        
    except Exception as e:
        debug_log(f"Error in get_usb_uri: {e}")
        return None

# -----------------------------
# Verify Printer Ready
# -----------------------------
def verify_printer_ready(printer_name, max_attempts=5):
    """Verify printer is properly configured and ready"""
    debug_log(f"Verifying printer {printer_name} is ready")
    
    for attempt in range(max_attempts):
        try:
            result = safe_subprocess_run(["lpstat", "-p", printer_name], timeout=5)
            
            if result and result.returncode == 0:
                status = result.stdout.lower()
                if "disabled" not in status and "stopped" not in status:
                    debug_log(f"Printer {printer_name} is ready")
                    return True
                else:
                    debug_log(f"Printer {printer_name} exists but disabled, attempt {attempt + 1}")
                    safe_subprocess_run(["cupsenable", printer_name], timeout=5)
            else:
                debug_log(f"Printer {printer_name} not found, attempt {attempt + 1}")
            
            time.sleep(1)
        except Exception as e:
            debug_log(f"Error verifying printer: {e}")
        
        time.sleep(1)
    
    return False

# -----------------------------
# Install Printer - Direct function (no GTK)
# -----------------------------
def install_printer_direct(printer_name, driver_uri, model=None):
    """Install printer directly without GTK callbacks"""
    debug_log(f"Installing printer {printer_name} with driver: {driver_uri}")
    
    try:
        usb_uri = get_usb_uri_for_printer(model)
        
        if not usb_uri:
            time.sleep(2)
            usb_uri = get_usb_uri_for_printer(model)
            
            if not usb_uri:
                return False, "Could not detect USB connection for printer."
        
        debug_log(f"Using USB URI: {usb_uri}")
        
        if printer_exists_in_cups(printer_name):
            debug_log(f"Removing existing printer: {printer_name}")
            safe_subprocess_run(["lpadmin", "-x", printer_name], timeout=10)
            time.sleep(1)
        
        cmd = ["lpadmin", "-p", printer_name, "-v", usb_uri, "-m", driver_uri, "-E"]
        result = safe_subprocess_run(cmd, timeout=30)
        
        if not result or result.returncode != 0:
            debug_log("Trying alternative installation method...")
            cmd = ["lpadmin", "-p", printer_name, "-m", driver_uri, "-E"]
            result = safe_subprocess_run(cmd, timeout=30)
            
            if not result or result.returncode != 0:
                error_msg = f"Failed to install printer: {result.stderr if result else 'Unknown error'}"
                return False, error_msg
        
        time.sleep(2)
        safe_subprocess_run(["cupsenable", printer_name], timeout=5)
        safe_subprocess_run(["cupsaccept", printer_name], timeout=5)
        safe_subprocess_run(["lpadmin", "-d", printer_name], timeout=5)
        
        if verify_printer_ready(printer_name):
            debug_log(f"Printer {printer_name} installed and verified successfully")
            return True, f"Printer '{printer_name}' installed successfully"
        else:
            debug_log(f"Printer {printer_name} installed but verification shows warnings")
            return True, f"Printer '{printer_name}' installed with warnings"
        
    except Exception as e:
        debug_log(f"Exception during installation: {e}")
        return False, f"Error during installation: {str(e)}"

# -----------------------------
# Test Printer with Logo
# -----------------------------
from PIL import Image, ImageDraw, ImageFont
import os
import tempfile
import time
import socket

from PIL import Image, ImageDraw, ImageFont
import os
import tempfile
import time

def test_printer(printer_name, status_callback=None):
    """Removes background noise and prints high-contrast Logo + Large Text"""
    debug_log(f"Testing printer: {printer_name}")
    logo_path = "/opt/printer-manager/logo.png"
    
    try:
        if not printer_exists_in_cups(printer_name):
            return False, f"Printer '{printer_name}' not found"

        # Width for standard POS (80mm = 512, 58mm = 384)
        canvas_width = 512  
        
        # 1. REMOVE BACKGROUND & PROCESS LOGO
        logo_img = None
        logo_height = 0
        if os.path.exists(logo_path):
            img = Image.open(logo_path).convert("RGBA")
            
            # Create a PURE WHITE background (Removes any gray/alpha noise)
            clean_bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
            
            # Composite the logo onto the white background
            clean_bg.paste(img, (0, 0), img)
            
            # Convert to Grayscale
            logo_raw = clean_bg.convert('L')
            
            # Resize
            w_ratio = canvas_width / float(logo_raw.size[0])
            logo_height = int(float(logo_raw.size[1]) * w_ratio)
            logo_raw = logo_raw.resize((canvas_width, logo_height), Image.Resampling.LANCZOS)
            
            # THRESHOLDING: Anything lighter than 200 becomes PURE WHITE (Paper)
            # This is the "secret sauce" to removing the dirty background
            logo_img = logo_raw.point(lambda x: 0 if x < 200 else 255, '1')

        # 2. DEFINE LARGE TEXT
        lines = [
            ("============================", 20),
            ("      PRINTER TEST PAGE", 35), # Large Header
            ("============================", 20),
            (f"Printer: {printer_name}", 28),
            (f"Date: {time.strftime('%Y-%m-%d %H:%M:%S')}", 28),
            (f"Host: {socket.gethostname()}", 28),
            (f"OS: {os.uname().sysname} {os.uname().release}", 28),
            ("", 20),
            ("", 40),
            ("      DESI PAYMENTS", 45) # Large Brand Name
        ]

        # Calculate height
        total_height = logo_height + 150 + sum([l[1] + 25 for l in lines])
        
        # 3. DRAW THE UNIFIED RECEIPT
        receipt = Image.new('1', (canvas_width, total_height), color=1) 
        draw = ImageDraw.Draw(receipt)
        
        y_cursor = 10
        if logo_img:
            receipt.paste(logo_img, (0, y_cursor))
            y_cursor += logo_height + 60

        # Bold Font path for Linux
        font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

        for text, size in lines:
            try:
                font = ImageFont.truetype(font_path, size)
            except:
                font = ImageFont.load_default()
            
            draw.text((20, y_cursor), text, font=font, fill=0)
            y_cursor += size + 25

        # 4. PRINT
        with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tmp:
            receipt.save(tmp.name)
            temp_file = tmp.name

        if status_callback:
            status_callback("Printing high-contrast receipt...")
        
        # Use lp without fitplot to keep pixels sharp
        result = safe_subprocess_run(["lp", "-d", printer_name, temp_file], timeout=30)
        
        os.unlink(temp_file)
        return (True, "Printed successfully") if result.returncode == 0 else (False, "Print Failed")

    except Exception as e:
        return False, str(e)


# -----------------------------
# Helper Functions
# -----------------------------
def safe_name(text):
    """Create a safe printer name from model"""
    name = re.sub(r"[^a-zA-Z0-9_-]", "_", text)
    if len(name) > 50:
        name = name[:50]
    return name

def open_main_app():
    """Open the main printer manager application"""
    debug_log("Opening main printer manager")
    
    display, display_type, real_user = get_active_display()
    
    if APP_LOCK_FILE.exists():
        try:
            with open(APP_LOCK_FILE, 'r') as f:
                old_pid = int(f.read().strip())
            try:
                os.kill(old_pid, 0)
                debug_log(f"App already running with PID {old_pid}")
                return
            except OSError:
                APP_LOCK_FILE.unlink()
        except:
            pass
    
    try:
        subprocess.run(["xhost", "+SI:localuser:root"], capture_output=True, timeout=5)
    except:
        pass
    
    env = os.environ.copy()
    env['DISPLAY'] = display
    env['GDK_BACKEND'] = 'x11'
    env['GSETTINGS_BACKEND'] = 'memory'
    env['NO_AT_BRIDGE'] = '1'
    
    # Set Xauthority
    if real_user and real_user != 'root':
        try:
            user_info = pwd.getpwnam(real_user)
            possible_xauth_paths = [
                f'{user_info.pw_dir}/.Xauthority',
                f'/run/user/{user_info.pw_uid}/xauth/Xauthority',
                f'/run/user/{user_info.pw_uid}/gdm/Xauthority',
            ]
            for path in possible_xauth_paths:
                if os.path.exists(path):
                    env['XAUTHORITY'] = path
                    debug_log(f"Using XAUTHORITY={path}")
                    break
            
            env['DBUS_SESSION_BUS_ADDRESS'] = f'unix:path=/run/user/{user_info.pw_uid}/bus'
            env['XDG_RUNTIME_DIR'] = f'/run/user/{user_info.pw_uid}'
        except:
            pass
    
    try:
        proc = subprocess.Popen(
            [sys.executable, __file__, "--app"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=env
        )
        debug_log(f"Main app process started with PID: {proc.pid}")
    except Exception as e:
        debug_log(f"Failed to open main app: {e}")

def show_install_dialog_process(model):
    """Launch installation dialog in a separate process with proper environment"""
    debug_log(f"Launching install dialog process for: {model}")
    
    display, display_type, real_user = get_active_display()
    debug_log(f"Using display for dialog: {display_type.upper()} - {display}")
    
    env = os.environ.copy()
    env['DISPLAY'] = display
    env['GDK_BACKEND'] = 'x11'
    env['GSETTINGS_BACKEND'] = 'memory'
    env['NO_AT_BRIDGE'] = '1'
    
    if real_user and real_user != 'root':
        try:
            user_info = pwd.getpwnam(real_user)
            user_uid = user_info.pw_uid
            user_home = user_info.pw_dir
            
            possible_xauth_paths = [
                f'{user_home}/.Xauthority',
                f'/run/user/{user_uid}/xauth/Xauthority',
                f'/run/user/{user_uid}/gdm/Xauthority',
            ]
            
            for path in possible_xauth_paths:
                if os.path.exists(path):
                    env['XAUTHORITY'] = path
                    debug_log(f"Using XAUTHORITY={path}")
                    break
            
            env['DBUS_SESSION_BUS_ADDRESS'] = f'unix:path=/run/user/{user_uid}/bus'
            env['XDG_RUNTIME_DIR'] = f'/run/user/{user_uid}'
            
        except Exception as e:
            debug_log(f"Error setting up environment for dialog: {e}")
    
    try:
        subprocess.run(["xhost", "+SI:localuser:root"], capture_output=True, timeout=5)
        debug_log("Added root to X server access list")
    except Exception as e:
        debug_log(f"xhost command failed: {e}")
    
    try:
        proc = subprocess.Popen(
            [sys.executable, __file__, "--install-dialog", model],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=env
        )
        debug_log(f"Install dialog process started with PID: {proc.pid}")
    except Exception as e:
        debug_log(f"Failed to start install dialog: {e}")

# -----------------------------
# Installation Dialog GUI
# -----------------------------
class InstallDialog(Gtk.Dialog):
    def __init__(self, parent, model, callback):
        super().__init__(title="New Printer Detected", parent=parent, flags=0)
        self.model = model
        self.callback = callback
        self.progress_dialog = None
        self.installation_completed = False
        self.callback_called = False
        
        self.set_modal(True)
        self.set_default_size(450, 300)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_border_width(10)
        
        self.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Install", Gtk.ResponseType.OK)
        
        content = self.get_content_area()
        content.set_spacing(10)
        content.set_margin_top(20)
        content.set_margin_bottom(20)
        content.set_margin_start(20)
        content.set_margin_end(20)
        
        icon = Gtk.Image.new_from_icon_name("printer", Gtk.IconSize.DIALOG)
        content.pack_start(icon, False, False, 0)
        
        title_label = Gtk.Label()
        title_label.set_markup("<span size='large' weight='bold'>New Printer Detected</span>")
        content.pack_start(title_label, False, False, 0)
        
        model_label = Gtk.Label()
        model_label.set_markup(f"<b>Model:</b> {model}")
        content.pack_start(model_label, False, False, 5)
        
        if model in PREDEFINED_DRIVERS:
            info = Gtk.Label()
            info.set_markup("<span foreground='green'>✓ Driver available - Click Install to set up</span>")
            content.pack_start(info, False, False, 5)
        else:
            info = Gtk.Label()
            info.set_markup("<span foreground='orange'>⚠ No predefined driver - Will search for compatible driver</span>")
            content.pack_start(info, False, False, 5)
        
        note = Gtk.Label()
        note.set_markup("<small><i>After installation, the Printer Manager will open automatically.</i></small>")
        note.set_margin_top(10)
        content.pack_start(note, False, False, 0)
        
        self.show_all()
    
    def do_response(self, response_id):
        if response_id == Gtk.ResponseType.OK:
            printer_name = safe_name(self.model)
            
            if self.model in PREDEFINED_DRIVERS:
                driver = PREDEFINED_DRIVERS[self.model]
                self.show_progress(printer_name, driver)
            else:
                self.search_and_install(printer_name)
        else:
            self.safe_callback(False, "Installation cancelled", None)
            self.destroy()
    
    def safe_callback(self, success, message, printer_name):
        if not self.callback_called:
            self.callback_called = True
            if self.callback:
                GLib.idle_add(lambda: self.callback(success, message, printer_name))
    
    def search_and_install(self, printer_name):
        self.hide()
        
        prog = Gtk.Dialog(title="Searching for Driver", parent=self, flags=0)
        prog.set_modal(True)
        prog.set_default_size(350, 150)
        prog.set_position(Gtk.WindowPosition.CENTER)
        prog.set_deletable(False)
        
        content = prog.get_content_area()
        content.set_spacing(10)
        content.set_margin_top(20)
        
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content.add(vbox)
        
        spinner = Gtk.Spinner()
        spinner.start()
        vbox.pack_start(spinner, True, True, 0)
        
        label = Gtk.Label(label=f"Searching for driver for {self.model}...")
        vbox.pack_start(label, True, True, 0)
        
        cancel_btn = Gtk.Button.new_with_label("Cancel")
        cancel_btn.connect("clicked", lambda w: prog.destroy())
        vbox.pack_start(cancel_btn, False, False, 0)
        
        prog.show_all()
        
        def search_thread():
            try:
                result = safe_subprocess_run(["lpinfo", "-m"], timeout=15)
                
                GLib.idle_add(prog.destroy)
                
                if result and result.returncode == 0:
                    drivers = result.stdout.splitlines()
                    matching = [d for d in drivers if self.model.lower() in d.lower()]
                    
                    if matching:
                        driver_uri = matching[0].split()[0]
                        GLib.idle_add(lambda: self.show_progress(printer_name, driver_uri))
                    else:
                        GLib.idle_add(prog.destroy)
                        self.safe_callback(False, f"No driver found for {self.model}", None)
                        GLib.idle_add(self.destroy)
                else:
                    GLib.idle_add(prog.destroy)
                    self.safe_callback(False, "Failed to search for drivers", None)
                    GLib.idle_add(self.destroy)
                    
            except Exception as e:
                GLib.idle_add(prog.destroy)
                self.safe_callback(False, f"Error: {str(e)}", None)
                GLib.idle_add(self.destroy)
        
        threading.Thread(target=search_thread, daemon=True).start()
    
    def show_progress(self, printer_name, driver):
        self.hide()
        
        self.progress_dialog = Gtk.Dialog(title="Installing Printer", parent=None, flags=0)
        self.progress_dialog.set_modal(True)
        self.progress_dialog.set_default_size(400, 220)
        self.progress_dialog.set_deletable(False)
        self.progress_dialog.set_position(Gtk.WindowPosition.CENTER)
        
        self.progress_dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL)
        
        content = self.progress_dialog.get_content_area()
        content.set_spacing(10)
        content.set_margin_top(20)
        content.set_margin_bottom(20)
        content.set_margin_start(20)
        content.set_margin_end(20)
        
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content.add(vbox)
        
        spinner = Gtk.Spinner()
        spinner.start()
        vbox.pack_start(spinner, True, True, 0)
        
        self.progress_label = Gtk.Label(label=f"Installing {printer_name}...")
        self.progress_label.set_line_wrap(True)
        vbox.pack_start(self.progress_label, True, True, 0)
        
        self.detail_label = Gtk.Label(label="Please wait...")
        self.detail_label.set_line_wrap(True)
        self.detail_label.set_markup("<small>Setting up printer driver...</small>")
        vbox.pack_start(self.detail_label, False, False, 0)
        
        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.set_show_text(True)
        vbox.pack_start(self.progress_bar, False, False, 0)
        
        self.progress_dialog.show_all()
        self.installation_completed = False
        
        def on_cancel(dialog, response_id):
            if response_id == Gtk.ResponseType.CANCEL and not self.installation_completed:
                debug_log("Installation cancelled by user")
                self.installation_completed = True
                dialog.destroy()
                self.safe_callback(False, "Installation cancelled by user", None)
                self.destroy()
        
        self.progress_dialog.connect("response", on_cancel)
        
        def update_progress(message, percent=None):
            GLib.idle_add(self.progress_label.set_text, message)
            if percent is not None:
                GLib.idle_add(self.progress_bar.set_fraction, percent / 100)
                GLib.idle_add(self.progress_bar.set_text, f"{percent}%")
        
        def update_detail(message):
            GLib.idle_add(self.detail_label.set_markup, f"<small>{message}</small>")
        
        def installation_callback(success, message, printer_name):
            if not self.installation_completed:
                self.installation_completed = True
                
                if success:
                    update_progress("Installation complete!", 100)
                    update_detail("Printer is ready to use")
                    
                    def finish():
                        if self.progress_dialog:
                            self.progress_dialog.destroy()
                        self.safe_callback(success, message, printer_name)
                        self.destroy()
                        open_main_app()
                    
                    GLib.timeout_add(1000, finish)
                else:
                    update_progress("Installation failed", 0)
                    update_detail(f"Error: {message[:100]}...")
                    
                    def fail():
                        if self.progress_dialog:
                            self.progress_dialog.destroy()
                        self.safe_callback(success, message, printer_name)
                        self.destroy()
                    
                    GLib.timeout_add(2000, fail)
        
        def install_thread():
            try:
                update_progress("Starting installation...", 10)
                update_detail("Preparing installation...")
                time.sleep(0.5)
                
                update_progress("Detecting USB connection...", 20)
                update_detail("Locating printer on USB bus...")
                time.sleep(0.5)
                
                update_progress("Installing printer driver...", 40)
                update_detail("Configuring CUPS...")
                
                success, message = install_printer_direct(printer_name, driver, self.model)
                
                if success and not self.installation_completed:
                    installation_callback(success, message, printer_name)
                
            except Exception as e:
                debug_log(f"Installation thread error: {e}")
                traceback.print_exc()
                if not self.installation_completed:
                    self.installation_completed = True
                    update_progress(f"Error: {str(e)}", 0)
                    update_detail(f"Exception: {str(e)}")
                    
                    def error_finish():
                        if self.progress_dialog:
                            self.progress_dialog.destroy()
                        self.safe_callback(False, str(e), None)
                        self.destroy()
                    
                    GLib.timeout_add(2000, error_finish)
        
        thread = threading.Thread(target=install_thread, daemon=True)
        thread.start()
    
    def on_cancel_installation(self, button):
        if not self.installation_completed:
            self.installation_completed = True
            if self.progress_dialog:
                self.progress_dialog.destroy()
            self.safe_callback(False, "Installation cancelled by user", None)
            self.destroy()

# -----------------------------
# Main Application Window
# -----------------------------
class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Printer Manager")
        
        self.set_default_size(800, 500)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_border_width(10)
        
        try:
            self.set_icon_name("printer")
        except:
            pass
        
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add(main_box)
        
        header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        main_box.pack_start(header_box, False, False, 0)
        
        icon = Gtk.Image.new_from_icon_name("printer", Gtk.IconSize.DIALOG)
        header_box.pack_start(icon, False, False, 0)
        
        title = Gtk.Label()
        title.set_markup("<span size='large' weight='bold'>Printer Manager</span>")
        header_box.pack_start(title, True, True, 0)
        
        self.status_label = Gtk.Label()
        self.status_label.set_text("Ready")
        header_box.pack_start(self.status_label, False, False, 0)
        
        refresh_icon = Gtk.Button.new_from_icon_name("view-refresh", Gtk.IconSize.BUTTON)
        refresh_icon.connect("clicked", lambda b: self.refresh_all())
        header_box.pack_start(refresh_icon, False, False, 0)
        
        self.notebook = Gtk.Notebook()
        main_box.pack_start(self.notebook, True, True, 0)
        
        self.create_printers_tab()
        self.create_drivers_tab()
        
        self.show_all()
        self.load_printers()
        self.connect("destroy", self.on_window_destroy)
    
    def on_window_destroy(self, widget):
        self.get_application().quit()
    
    def create_printers_tab(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(10)
        box.set_margin_bottom(10)
        box.set_margin_start(10)
        box.set_margin_end(10)
        
        list_frame = Gtk.Frame(label=" Installed Printers ")
        list_frame.set_shadow_type(Gtk.ShadowType.ETCHED_IN)
        box.pack_start(list_frame, True, True, 0)
        
        self.printer_list_store = Gtk.ListStore(str, str, str)
        self.printer_tree = Gtk.TreeView(model=self.printer_list_store)
        self.printer_tree.set_headers_visible(True)
        
        renderer = Gtk.CellRendererText()
        
        col1 = Gtk.TreeViewColumn("Printer Name", renderer, text=0)
        col1.set_expand(True)
        self.printer_tree.append_column(col1)
        
        col2 = Gtk.TreeViewColumn("Status", renderer, text=1)
        col2.set_min_width(150)
        self.printer_tree.append_column(col2)
        
        col3 = Gtk.TreeViewColumn("Jobs", renderer, text=2)
        col3.set_min_width(80)
        self.printer_tree.append_column(col3)
        
        self.printer_selection = self.printer_tree.get_selection()
        self.printer_selection.connect("changed", self.on_printer_selection_changed)
        
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled.add(self.printer_tree)
        list_frame.add(scrolled)
        
        self.printer_info_label = Gtk.Label()
        self.printer_info_label.set_line_wrap(True)
        self.printer_info_label.set_halign(Gtk.Align.START)
        box.pack_start(self.printer_info_label, False, False, 5)
        
        action_box = Gtk.ButtonBox.new(Gtk.Orientation.HORIZONTAL)
        action_box.set_layout(Gtk.ButtonBoxStyle.CENTER)
        action_box.set_spacing(10)
        box.pack_start(action_box, False, False, 0)
        
        refresh_btn = Gtk.Button.new_with_label("Refresh List")
        refresh_btn.connect("clicked", lambda b: self.load_printers())
        action_box.add(refresh_btn)
        
        self.test_btn = Gtk.Button.new_with_label("Test Print")
        self.test_btn.connect("clicked", self.on_test_printer)
        self.test_btn.set_sensitive(False)
        action_box.add(self.test_btn)
        
        delete_btn = Gtk.Button.new_with_label("Delete Printer")
        delete_btn.connect("clicked", self.on_delete_printer)
        delete_btn.set_sensitive(False)
        action_box.add(delete_btn)
        
        self.notebook.append_page(box, Gtk.Label(label="Printers"))
    
    def create_drivers_tab(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(10)
        box.set_margin_bottom(10)
        box.set_margin_start(10)
        box.set_margin_end(10)
        
        drivers_frame = Gtk.Frame(label=" Predefined Driver Mappings ")
        drivers_frame.set_shadow_type(Gtk.ShadowType.ETCHED_IN)
        box.pack_start(drivers_frame, True, True, 0)
        
        drivers_list = Gtk.ListStore(str, str)
        for model, driver in PREDEFINED_DRIVERS.items():
            drivers_list.append([model, driver])
        
        treeview = Gtk.TreeView(model=drivers_list)
        treeview.set_headers_visible(True)
        
        renderer = Gtk.CellRendererText()
        col1 = Gtk.TreeViewColumn("Printer Model", renderer, text=0)
        col1.set_expand(True)
        treeview.append_column(col1)
        
        col2 = Gtk.TreeViewColumn("Driver", renderer, text=1)
        col2.set_expand(True)
        treeview.append_column(col2)
        
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled.add(treeview)
        drivers_frame.add(scrolled)
        
        self.notebook.append_page(box, Gtk.Label(label="Drivers"))
    
    def load_printers(self):
        self.printer_list_store.clear()
        
        try:
            result = safe_subprocess_run(["lpstat", "-p"], timeout=5)
            
            if result and result.returncode == 0:
                printers_found = False
                for line in result.stdout.splitlines():
                    if line.startswith('printer'):
                        parts = line.split()
                        if len(parts) >= 2:
                            printer_name = parts[1]
                            state = ' '.join(parts[2:]) if len(parts) > 2 else "idle"
                            
                            job_result = safe_subprocess_run(["lpstat", "-o", printer_name], timeout=5)
                            job_count = len(job_result.stdout.strip().split('\n')) if job_result and job_result.stdout.strip() else 0
                            job_text = f"{job_count} job(s)" if job_count > 0 else "0 jobs"
                            
                            self.printer_list_store.append([printer_name, state, job_text])
                            printers_found = True
                
                if not printers_found:
                    self.printer_list_store.append(["No printers installed", "", ""])
            else:
                self.printer_list_store.append(["Error loading printers", "", ""])
                
        except Exception as e:
            debug_log(f"Error loading printers: {e}")
            self.printer_list_store.append([f"Error: {str(e)}", "", ""])
    
    def refresh_all(self):
        self.load_printers()
        self.status_label.set_text("Refreshed at " + time.strftime('%H:%M:%S'))
    
    def on_printer_selection_changed(self, selection):
        model, tree_iter = selection.get_selected()
        if tree_iter:
            printer_name = model[tree_iter][0]
            self.test_btn.set_sensitive(True)
            
            result = safe_subprocess_run(["lpstat", "-v", printer_name], timeout=5)
            uri = result.stdout.strip() if result and result.returncode == 0 else "Unknown"
            
            result = safe_subprocess_run(["lpstat", "-p", printer_name], timeout=5)
            status = result.stdout.strip() if result and result.returncode == 0 else "Unknown"
            
            info = f"<b>Printer:</b> {printer_name}\n"
            info += f"<b>Status:</b> {status}\n"
            info += f"<b>URI:</b> {uri}"
            self.printer_info_label.set_markup(info)
        else:
            self.test_btn.set_sensitive(False)
    
    def on_test_printer(self, button):
        selection = self.printer_selection.get_selected()
        if not selection[1]:
            return
        
        printer_name = self.printer_list_store[selection[1]][0]
        debug_log(f"Testing printer: {printer_name}")
        
        dialog = Gtk.Dialog(title="Test Print", parent=self, flags=0)
        dialog.set_modal(True)
        dialog.set_default_size(450, 200)
        dialog.set_deletable(False)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL)
        
        content = dialog.get_content_area()
        content.set_spacing(10)
        content.set_margin_top(20)
        content.set_margin_bottom(20)
        content.set_margin_start(20)
        content.set_margin_end(20)
        
        spinner = Gtk.Spinner()
        spinner.start()
        content.pack_start(spinner, True, True, 0)
        
        label = Gtk.Label(label=f"Testing printer: {printer_name}")
        content.pack_start(label, True, True, 0)
        
        status_label = Gtk.Label(label="Starting...")
        status_label.set_line_wrap(True)
        content.pack_start(status_label, False, False, 5)
        
        dialog.show_all()
        
        def update_status(text):
            GLib.idle_add(status_label.set_text, text)
        
        def test_thread():
            try:
                success, message = test_printer(printer_name, update_status)
                GLib.idle_add(dialog.destroy)
                
                if success:
                    GLib.idle_add(lambda: self.show_message("Success", message))
                else:
                    GLib.idle_add(lambda: self.show_message("Error", message, is_error=True))
                    
            except Exception as e:
                GLib.idle_add(dialog.destroy)
                GLib.idle_add(lambda: self.show_message("Error", str(e), is_error=True))
        
        threading.Thread(target=test_thread, daemon=True).start()
    
    def on_delete_printer(self, button):
        selection = self.printer_selection.get_selected()
        if not selection[1]:
            return
        
        printer_name = self.printer_list_store[selection[1]][0]
        
        dialog = Gtk.MessageDialog(
            parent=self,
            flags=0,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.YES_NO,
            text=f"Delete printer '{printer_name}'?"
        )
        dialog.format_secondary_text("This will permanently remove the printer from your system.")
        
        if dialog.run() == Gtk.ResponseType.YES:
            safe_subprocess_run(["cancel", "-a", printer_name], timeout=5)
            time.sleep(1)
            result = safe_subprocess_run(["lpadmin", "-x", printer_name], timeout=10)
            if result and result.returncode == 0:
                self.load_printers()
                self.show_message("Success", f"Printer '{printer_name}' deleted successfully")
            else:
                self.show_message("Error", f"Failed to delete printer", is_error=True)
        
        dialog.destroy()
    
    def show_message(self, title, message, is_error=False):
        dialog = Gtk.MessageDialog(
            parent=self,
            flags=0,
            message_type=Gtk.MessageType.ERROR if is_error else Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.OK,
            text=title
        )
        dialog.format_secondary_text(message)
        dialog.run()
        dialog.destroy()

# -----------------------------
# Main Application
# -----------------------------
class PrinterApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="com.printer.manager")
        self.main_window = None
        self.lock_fd = None
    
    def do_activate(self):
        display, display_type, real_user = get_active_display()
        os.environ['DISPLAY'] = display
        os.environ['GDK_BACKEND'] = 'x11'
        os.environ['GSETTINGS_BACKEND'] = 'memory'
        os.environ['NO_AT_BRIDGE'] = '1'
        
        if real_user and real_user != 'root':
            try:
                user_info = pwd.getpwnam(real_user)
                possible_xauth_paths = [
                    f'{user_info.pw_dir}/.Xauthority',
                    f'/run/user/{user_info.pw_uid}/xauth/Xauthority',
                    f'/run/user/{user_info.pw_uid}/gdm/Xauthority',
                ]
                for path in possible_xauth_paths:
                    if os.path.exists(path):
                        os.environ['XAUTHORITY'] = path
                        break
            except:
                pass
        
        if APP_LOCK_FILE.exists():
            try:
                with open(APP_LOCK_FILE, 'r') as f:
                    old_pid = int(f.read().strip())
                try:
                    os.kill(old_pid, 0)
                    debug_log(f"Process {old_pid} is still running")
                except OSError:
                    APP_LOCK_FILE.unlink()
            except:
                pass
        
        self.lock_fd = acquire_lock(APP_LOCK_FILE)
        if not self.lock_fd:
            debug_log("Printer Manager already running")
            return
        
        if not self.main_window:
            self.main_window = MainWindow(self)
        self.main_window.present()
        self.add_window(self.main_window)
    
    def do_shutdown(self):
        if self.lock_fd:
            release_lock(self.lock_fd, APP_LOCK_FILE)
        super().do_shutdown()

# -----------------------------
# Service Class
# -----------------------------
class PrinterService:
    def __init__(self):
        self.running = True
        self.processed_printers = set()
        
        signal.signal(signal.SIGINT, self.signal_handler)
        signal.signal(signal.SIGTERM, self.signal_handler)
    
    def signal_handler(self, signum, frame):
        debug_log("Received stop signal")
        self.running = False
    
    def run(self):
        debug_log("=" * 50)
        debug_log("Printer Auto Setup Service Started")
        
        display, display_type, real_user = get_active_display()
        debug_log(f"Active display detected: {display_type.upper()} - {display}")
        if real_user:
            debug_log(f"Real user: {real_user}")
        
        debug_log("Monitoring for USB printer connections...")
        debug_log("=" * 50)
        
        while self.running:
            try:
                current_printers = set(get_usb_printers())
                
                for printer_model in current_printers:
                    if not printer_model:
                        continue
                    
                    printer_name = safe_name(printer_model)
                    
                    if printer_model in self.processed_printers:
                        continue
                    
                    self.processed_printers.add(printer_model)
                    
                    debug_log(f"⭐ USB PRINTER CONNECTED: {printer_model}")
                    
                    if printer_exists_in_cups(printer_name):
                        open_main_app()
                        debug_log(f"Printer '{printer_model}' is already installed")
                    else:
                        debug_log(f"New printer detected - showing installation dialog")
                        show_install_dialog_process(printer_model)
                
                for printer in list(self.processed_printers):
                    if printer not in current_printers:
                        self.processed_printers.discard(printer)
                        debug_log(f"Removed {printer} from processed list")
                
                time.sleep(SCAN_INTERVAL)
                
            except Exception as e:
                debug_log(f"Error in service loop: {e}")
                traceback.print_exc()
                time.sleep(SCAN_INTERVAL)
        
        debug_log("Service stopped")

# -----------------------------
# Main
# -----------------------------
def main():
    # Handle installation dialog subcommand
    if len(sys.argv) > 2 and sys.argv[1] == "--install-dialog":
        model = sys.argv[2]
        print(f"Starting installation dialog for: {model}")
        
        display, display_type, real_user = get_active_display()
        os.environ['DISPLAY'] = display
        os.environ['GDK_BACKEND'] = 'x11'
        os.environ['GSETTINGS_BACKEND'] = 'memory'
        os.environ['NO_AT_BRIDGE'] = '1'
        
        if os.geteuid() == 0:
            try:
                subprocess.run(["xhost", "+SI:localuser:root"], capture_output=True, timeout=5)
                print("Added root to X server access list")
            except:
                pass
        
        if real_user and real_user != 'root':
            try:
                user_info = pwd.getpwnam(real_user)
                possible_xauth_paths = [
                    f'{user_info.pw_dir}/.Xauthority',
                    f'/run/user/{user_info.pw_uid}/xauth/Xauthority',
                    f'/run/user/{user_info.pw_uid}/gdm/Xauthority',
                ]
                for path in possible_xauth_paths:
                    if os.path.exists(path):
                        os.environ['XAUTHORITY'] = path
                        print(f"Using XAUTHORITY={path}")
                        break
                
                os.environ['DBUS_SESSION_BUS_ADDRESS'] = f'unix:path=/run/user/{user_info.pw_uid}/bus'
                os.environ['XDG_RUNTIME_DIR'] = f'/run/user/{user_info.pw_uid}'
            except Exception as e:
                print(f"Error setting up Xauthority: {e}")
        
        Gtk.init([])
        
        def callback(success, message, printer_name):
            print(f"Installation callback: success={success}, printer={printer_name}")
            if success and printer_name:
                open_main_app()
            Gtk.main_quit()
        
        dialog = InstallDialog(None, model, callback)
        dialog.show_all()
        Gtk.main()
        return 0
    
    # Handle GUI app mode
    if len(sys.argv) > 1 and sys.argv[1] in ["--app", "-a"]:
        print("Starting Printer Manager GUI...")
        
        display, display_type, real_user = get_active_display()
        os.environ['DISPLAY'] = display
        os.environ['GDK_BACKEND'] = 'x11'
        os.environ['GSETTINGS_BACKEND'] = 'memory'
        os.environ['NO_AT_BRIDGE'] = '1'
        
        if real_user and real_user != 'root':
            try:
                user_info = pwd.getpwnam(real_user)
                possible_xauth_paths = [
                    f'{user_info.pw_dir}/.Xauthority',
                    f'/run/user/{user_info.pw_uid}/xauth/Xauthority',
                    f'/run/user/{user_info.pw_uid}/gdm/Xauthority',
                ]
                for path in possible_xauth_paths:
                    if os.path.exists(path):
                        os.environ['XAUTHORITY'] = path
                        break
            except:
                pass
        
        if os.geteuid() == 0:
            try:
                subprocess.run(["xhost", "+SI:localuser:root"], capture_output=True, timeout=5)
                print("Added root to X server access list")
            except:
                pass
        
        app = PrinterApp()
        sys.argv.pop(1)
        return app.run(sys.argv)
    
    # Service mode
    print("Starting Printer Manager Service (background mode)...")
    print("Monitor USB printers without GUI")
    
    service = PrinterService()
    service.run()
    return 0

if __name__ == "__main__":
    main()