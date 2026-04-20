# Create the main script
cat > /usr/local/bin/disable-all-gnome-shortcuts.sh << 'EOF'
#!/bin/bash
# disable-all-gnome-shortcuts.sh

# Flag file to ensure it runs only once
FLAG_FILE="$HOME/.config/gnome-shortcuts-disabled"

# Check if already ran
if [ -f "$FLAG_FILE" ]; then
    exit 0
fi

# Wait for GNOME session to fully initialize
sleep 2

echo "Disabling all GNOME keyboard shortcuts for user: $USER"

# ===== Window Manager =====
gsettings set org.gnome.desktop.wm.keybindings close "[]"
gsettings set org.gnome.desktop.wm.keybindings maximize "[]"
gsettings set org.gnome.desktop.wm.keybindings minimize "[]"
gsettings set org.gnome.desktop.wm.keybindings unmaximize "[]"
gsettings set org.gnome.desktop.wm.keybindings move-to-workspace-left "[]"
gsettings set org.gnome.desktop.wm.keybindings move-to-workspace-right "[]"
gsettings set org.gnome.desktop.wm.keybindings switch-applications "[]"
gsettings set org.gnome.desktop.wm.keybindings switch-windows "[]"
gsettings set org.gnome.desktop.wm.keybindings switch-group "[]"
gsettings set org.gnome.desktop.wm.keybindings switch-panels "[]"
gsettings set org.gnome.desktop.wm.keybindings show-desktop "[]"
gsettings set org.gnome.desktop.wm.keybindings panel-run-dialog "[]"

# ===== GNOME Shell =====
gsettings set org.gnome.mutter overlay-key ''
gsettings set org.gnome.shell.keybindings toggle-overview "[]"
gsettings set org.gnome.shell.keybindings toggle-application-view "[]"
gsettings set org.gnome.shell.keybindings focus-active-notification "[]"

# ===== Media Keys =====
gsettings set org.gnome.settings-daemon.plugins.media-keys home "[]"
gsettings set org.gnome.settings-daemon.plugins.media-keys logout "[]"
gsettings set org.gnome.settings-daemon.plugins.media-keys screensaver "[]"
gsettings set org.gnome.settings-daemon.plugins.media-keys help "[]"
gsettings set org.gnome.settings-daemon.plugins.media-keys www "[]"
gsettings set org.gnome.settings-daemon.plugins.media-keys email "[]"

# ===== System Navigation =====
gsettings set org.gnome.desktop.wm.keybindings switch-to-workspace-left "[]"
gsettings set org.gnome.desktop.wm.keybindings switch-to-workspace-right "[]"
gsettings set org.gnome.desktop.wm.keybindings switch-to-workspace-up "[]"
gsettings set org.gnome.desktop.wm.keybindings switch-to-workspace-down "[]"

# ===== Custom Shortcuts =====
gsettings set org.gnome.settings-daemon.plugins.media-keys custom-keybindings "[]"

# Create flag file to prevent re-running
mkdir -p "$HOME/.config"
touch "$FLAG_FILE"

echo "GNOME shortcuts disabled for $USER"
EOF

chmod +x /usr/local/bin/disable-all-gnome-shortcuts.sh

# Create autostart for new users
mkdir -p /etc/skel/.config/autostart

cat > /etc/skel/.config/autostart/disable-shortcuts.desktop << 'EOF'
[Desktop Entry]
Type=Application
Name=Disable GNOME Shortcuts
Comment=Disables all keyboard shortcuts on first login
Exec=/usr/local/bin/disable-all-gnome-shortcuts.sh
Hidden=false
NoDisplay=false
X-GNOME-Autostart-enabled=true
OnlyShowIn=GNOME;
X-GNOME-Autostart-Phase=Applications
EOF

# Make sure the script works for existing users too (if any)
if [ -d /home ]; then
    for userdir in /home/*; do
        if [ -d "$userdir" ]; then
            username=$(basename "$userdir")
            mkdir -p "$userdir/.config/autostart"
            cp /etc/skel/.config/autostart/disable-shortcuts.desktop "$userdir/.config/autostart/"
            chown -R "$username:$username" "$userdir/.config"
        fi
    done
fi

echo "Setup complete! New users will have shortcuts disabled on first login."