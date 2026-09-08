# MetalExpress — VPS Deployment Guide

A Next.js 15 (App Router) app. These steps build and run it on any Linux VPS.

---

## 1. Requirements

- **Node.js 20 LTS** (or 18.18+). Check: `node -v`
- npm (comes with Node)
- (Recommended) **pm2** to keep the app running: `npm i -g pm2`
- (Recommended) **nginx** as a reverse proxy + HTTPS

Install Node 20 on Ubuntu/Debian:
```bash
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt-get install -y nodejs
```

---

## 2. Upload & unzip

```bash
# from your machine
scp metalexpress-deploy.zip user@YOUR_VPS_IP:/var/www/

# on the VPS
cd /var/www
unzip metalexpress-deploy.zip -d metalexpress
cd metalexpress
```

---

## 3. Razorpay keys (.env.local)

Create `.env.local` in the project root (this file is NOT in the zip for security):

```bash
cp .env.local.example .env.local
nano .env.local
```

Fill in your keys (use **live** keys for production):
```
RAZORPAY_KEY_ID=rzp_live_xxxxxxxxxxxxx
RAZORPAY_KEY_SECRET=xxxxxxxxxxxxxxxxxxxxxxxx
NEXT_PUBLIC_RAZORPAY_KEY_ID=rzp_live_xxxxxxxxxxxxx
```
> Without keys, checkout still loads but shows a "test mode — add keys" message instead of charging.

---

## 4. Install & build

```bash
npm ci          # clean install from package-lock.json (or: npm install)
npm run build    # production build
```

---

## 5. Run

**Quick test:**
```bash
npm start        # serves on http://localhost:3000
```

**Production (pm2 — survives reboots):**
```bash
pm2 start npm --name metalexpress -- start
pm2 save
pm2 startup      # follow the printed command to enable on boot
```

Useful: `pm2 logs metalexpress` · `pm2 restart metalexpress` · `pm2 stop metalexpress`

To change the port: `PORT=8080 pm2 start npm --name metalexpress -- start`

---

## 6. nginx reverse proxy (+ your domain)

`/etc/nginx/sites-available/metalexpress`:
```nginx
server {
    listen 80;
    server_name yourdomain.com www.yourdomain.com;

    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_cache_bypass $http_upgrade;
    }
}
```
Enable + reload:
```bash
sudo ln -s /etc/nginx/sites-available/metalexpress /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

**Free HTTPS (Let's Encrypt):**
```bash
sudo apt-get install -y certbot python3-certbot-nginx
sudo certbot --nginx -d yourdomain.com -d www.yourdomain.com
```

---

## 7. Updating later

Re-upload the new zip (or `git pull` if you put it in git), then:
```bash
npm ci && npm run build && pm2 restart metalexpress
```

---

## Notes

- **Images & videos** are bundled in `public/` — no extra setup.
- To edit prices, card names, FAQs, testimonials → `src/lib/products.ts`, then rebuild.
- The checkout page collects details client-side and passes them to Razorpay. There is **no backend/database yet** — add one later to persist orders (e.g. a Razorpay webhook → DB).
