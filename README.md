# Virtu OS

A lightweight, browser-based file sharing hub for your local network. One computer runs the server; everyone else opens a link in their web browser to browse, upload and download files. Nothing needs to be installed or run on the other devices.

## Features

- **Browser access:** no client software, scripts or installers for visitors
- **File management:** browse folders, upload (including drag and drop), download, create folders and delete items
- **Password protection:** sign-in with a session cookie
- **Sandboxed storage:** all access is confined to the `server_storage` folder
- **Streamed transfers:** files move in chunks with a live progress bar, and uploads are written safely so an interrupted transfer never leaves a broken file
- **Zero dependencies:** the host needs only Python's standard library
- **Responsive interface:** works on desktop and mobile, with light and dark themes

## Requirements

- Python 3.8 or newer (host computer only)
- A web browser on every other device
- All devices on the same local network

## Project structure

```
Virtu-OS/
├── server.py          # HTTP server and JSON API
├── web/
│   └── index.html     # Browser interface served by the server
└── server_storage/    # Shared files (created automatically)
```

## Quick start

1. Open a terminal in the `Virtu-OS` folder on the host computer.
2. Start the server with a password of your choice:

   ```bash
   # Windows (PowerShell)
   $env:VIRTU_PASSWORD="choose-a-password"; python server.py

   # Windows (cmd)
   set VIRTU_PASSWORD=choose-a-password
   python server.py

   # macOS / Linux
   VIRTU_PASSWORD=choose-a-password python3 server.py
   ```

3. The terminal prints the address to share:

   ```
   [+] Storage folder : /path/to/Virtu-OS/server_storage
   [+] Password       : choose-a-password
   [+] Share this link: http://192.168.0.108:8200
   ```

4. Open that link in a browser on any device on the same network and sign in.
5. Press `Ctrl+C` in the terminal to stop the server. Uploaded files remain in `server_storage`.

## Configuration

| Environment variable | Default | Description |
|---|---|---|
| `VIRTU_PASSWORD` | random, printed at startup | Password required to sign in |
| `VIRTU_PORT` | `8200` | Port the server listens on |

Other limits are set as constants at the top of `server.py`, such as `MAX_UPLOAD` (2 GB per file).

## Usage

| Action | How |
|---|---|
| Browse | Click a folder; use the path bar to go back |
| Upload | Click **Upload**, or drag files onto the file list |
| Download | Click **Download** next to a file |
| Create a folder | Click **New folder** |
| Delete | Click **Delete** next to an item (folders must be empty) |

## API reference

All endpoints except `/` and `/api/login` require the session cookie set at sign-in. Paths are relative to `server_storage`.

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Serves the web interface |
| `POST` | `/api/login` | Body `{"password": "..."}`; sets the session cookie |
| `GET` | `/api/list?path=` | Lists a folder |
| `GET` | `/api/download?path=` | Downloads a file |
| `POST` | `/api/upload?path=&name=` | Uploads the raw request body as a file |
| `POST` | `/api/mkdir?path=&name=` | Creates a folder |
| `POST` | `/api/delete?path=` | Deletes a file or an empty folder |

## Security

Virtu OS is designed for trusted local networks.

- All paths are resolved against the storage folder, so `..`, absolute paths and symlinks cannot reach files outside it.
- Passwords are compared in constant time, and failed sign-ins are delayed.
- Sessions use an `HttpOnly`, `SameSite=Strict` cookie, and sessions are held in memory, so restarting the server signs everyone out.
- **Traffic is not encrypted.** The password and file contents travel over plain HTTP. Do not expose the server to the internet, and avoid untrusted or public Wi-Fi.
- There is a single shared password and no per-user accounts or permissions.

## Troubleshooting

| Problem | Solution |
|---|---|
| `UI file not found` | Create a folder named `web` next to `server.py` and place `index.html` inside it |
| Works on the host but not on other devices | Allow Python through the firewall on private networks. Some guest Wi-Fi networks also block device-to-device traffic |
| Printed IP looks wrong (for example `127.0.0.1`) | Find your IPv4 address with `ipconfig` (Windows) or `ifconfig` / `ip a` (macOS, Linux) and use `http://<address>:8200` |
| `Address already in use` | Another program is using the port; set a different `VIRTU_PORT` |
| Link stops working after a restart | Routers often assign a new IP address; use the link printed at startup |

## Limitations

- No HTTPS, user accounts, file renaming or folder download
- Uploads with an existing name overwrite the old file
- The sign-in session list is cleared whenever the server restarts

## License

Released under the [MIT License](LICENSE).
