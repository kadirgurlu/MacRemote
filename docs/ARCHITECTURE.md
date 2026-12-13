# Mimari

```mermaid
flowchart LR
  T["Android / iPad PWA"] <-->|HTTPS JPEG + JSON| H["Python Host"]
  H --- A["Tek kullanımlık kod / token / oturum"]
  H <-->|"Yerel stdin JSON / stdout framed JPEG"| N["Swift Agent"]
  N --> S["ScreenCaptureKit"]
  N --> C["CGEvent · Accessibility"]
```

Python sunucusu web istemcisini ve API'yi aynı HTTPS origin'den sunar. Native yardımcı ağ soketi açmaz; yalnızca Python'un oluşturduğu iki yerel pipe ile haberleşir. Görüntü kodlanmış JPEG olarak bellekte tek kare halinde tutulur ve yalnızca oturuma gönderilir. Kontrol olayları tip, boyut, koordinat ve tuş allowlist doğrulamasından geçtikten sonra bounded kuyruğa iletilir.

- `auth.py`: Eşleştirme, süre, oran sınırlama, oturum iptali.
- `protocol.py`: Fare/klavye şema doğrulaması.
- `server.py`: Sınırlı HTTPS worker, API, güvenlik başlıkları, statik dosya allowlist.
- `bridge.py`: Native süreç, framed JPEG okuma, JSON event sırası, release.
- `tls.py`: Yerel CA / TLS yapılandırması.
- `native/MacRemoteAgent.swift`: Ana display capture, boyut/fps yapılandırması, CGEvent injection, watchdog.
- `web/app.js`: PWA eşleştirme, ekran polling, ordered batch giriş kuyruğu, touch/trackpad/keyboard.
  
## API sözleşmesi

Tüm istekler HTTPS. Mutasyonlar POST ve doğru Origin + JSON gerektirir.

| Endpoint | Metot | Yetki | Açıklama |
|---|---|---|---|
| / | GET | Yok | PWA giriş |
| /api/pair | POST | Kod | `{"code":"..."}` |
| /api/status | GET | Oturum | Capture hazır mı, demo mu |
| /api/frame?after=7 | GET | Oturum | JPEG, X-Frame-Number; aynı karede 204 |
| /api/input | POST | Oturum | `{"events":[...]}` |
| /api/logout | POST | Oturum | `{}` ile iptal, yeni kod terminalde |

Giriş tipi örnekleri:

```json
{"events":[
  {"type":"move","x":0.5,"y":0.5},
  {"type":"button","button":"left","x":0.5,"y":0.5,"down":true},
  {"type":"button","button":"left","x":0.5,"y":0.5,"down":false},
  {"type":"scroll","dx":0,"dy":-3},
  {"type":"key","code":"Enter","down":true},
  {"type":"key","code":"Enter","down":false},
  {"type":"text","text":"Merhaba"},
  {"type":"release"}
]}
```

Koordinat 0–1 aralığında ana ekran geometrisine normalize edilir. Scroll birimi satırdır. Tuş kodları DOM `KeyboardEvent.code` allowlist'ine dayanır; macOS klavye yerleşimine göre yorumlanır. Unicode metin ayrı olaydır.

## Transport

V0.1.0, doğruluğu ve bağımlılık sayısını düşük tutmak için web istemcisinde HTTPS JPEG polling kullanır. Bu bir WebRTC veya uzaktan ses sistemi değildir. 10 FPS varsayılan polling, helper 1–15 FPS hedefi; değişmeyen görüntüye 204 yanıtı. Gerçek throughput ve latency ölçülmelidir. Uzun vadede H.264 / WebRTC ve TURN altyapısı değerlendirilebilir.

## Ağ
Bir veya birkaç özel IP'de aynı port. Private VPN hizmeti üçüncü taraf veya self-hosted olarak ayrı kurulur. VPN + TLS kullanılır; genel internet port forwarding yapılmaz. Oturum IP değişiminde aynı origin üzerinden sürer; ayrı host'lar ayrı çerez kabına sahiptir.
