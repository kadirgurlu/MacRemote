# Güvenlik

MacRemote bir kişisel, açıkça yetkilendirilmiş uzaktan masaüstü prototipidir. Genel internete açık servis olarak kullanılmamalıdır. Güvenlik tasarımı bağımsız bir uzman denetiminden geçmemiştir.

## Mevcut korumalar
- Ekran ve erişilebilirlik izinleri macOS tarafından verilir; izinleri aşma mekanizması yoktur.
- Ekran yakalama, kullanıcının terminalde sunucuyu manuel başlatmasıyla etkin olur. Otomatik başlangıç, gizli servis ve uzaktan kurulum yoktur.
- Yalnızca belirli özel ağ / VPN IP adresleri; wildcard ve genel IP'ye bağlanma reddedilir. TLS 1.2+ zorunludur.
- 144 bit kriptografik rastgele tek kullanımlık eşleştirme kodu sadece Mac terminalinde gösterilir; oturum token'ı 256 bittir ve sunucuda hash olarak bellekte tutulur.
- Tek aktif oturum; 5 eşleştirme denemesi/dakika; 8 saat mutlak süre, 5 dakika iletişimsizlik süresi. Canlı ekran istekleri iletişim sayılır. Süre bittiğinde yeniden eşleştirme gerekir.
- Secure, HttpOnly, SameSite=Strict, host-only çerez. Kontrol istekleri JSON, aynı HTTPS Origin ve izinli Host gerektirir. Cross-Origin Resource Policy, CSP ve önbelleğe almama başlıkları kullanılır.
- Ekran/giriş API'si kimlik doğrulaması gerektirir. Ekran veya tuş kayıtları diske yazılmaz; demo görüntüsü sentetiktir. PWA service worker yalnızca ağdan okur, içerik önbelleğe alınmaz.
- API yalnızca doğrulanmış fare/klavye olaylarını kabul eder; komut çalıştırma, dosya gönderme ve dosya okuma endpoint'i yoktur. Bounded queue, 64 olaylık batch ve 240 olay/saniye sınırı.
- Oturum sonlandırıldığında tuşlar/fare düğmeleri serbest bırakılır; bağlantı kopması durumunda yerel yardımcı yaklaşık 3–4 saniye içinde basılı girdileri bırakmaya çalışır.
- Ctrl+C veya SIGTERM tek oturumu iptal eder, yardımcı prosesi kapatır. Sertifika anahtarları, cihazlar ve loglar GitHub'a gönderilmemelidir.

## Tehdit modeli ve sınırlar
- Ağdaki saldırganlara karşı TLS ve güvenilir CA doğrulaması gerekir. Sertifika uyarısını atlamayın.
- CA kurmak sistem güven deposunu değiştirir. Yalnızca kendi oluşturduğunuz CA'yı güvenli biçimde aktarın, kullanılan parmak izini doğrulayın ve gerek kalmadığında kaldırın. CA özel anahtarı geçici özel dizinde oluşturulur, sertifika üretimi bittiğinde dosya silinir; güvenli fiziksel silme garantisi verilmez.
- Anahtarın ele geçirilmesi halinde sertifika ve CA'yı değiştirip eski CA'yı tabletlerden kaldırın.
- Eşleştirme kodunu gören kişi erişebilir. Kodu kimseyle paylaşmayın. Kod, kullanılana veya sunucu durdurulana kadar geçerlidir.
- Bir oturum açıldığında aynı tarayıcı profilindeki sekmeler çerezi paylaşabilir. Tabletiniz kilitsizken kontrol hakkına sahip olabilir; cihaz kilidi kullanın.
- Erişim kontrolü gerçek VPN ACL'lerinin yerini tutmaz. Bir saldırganın özel ağ hizmetine ulaşabilmesi denial-of-service'e neden olabilir. MacRemote, kurumsal veya internete açık dağıtım için tasarlanmamıştır.
- Herhangi bir yetkili uzak kontrol aracı gibi MacRemote, eşleştirilen kullanıcıya ekrandaki hassas verilere erişim ve giriş yetkisi verir. Yalnızca kişisel, güvenilen cihazlarla kullanın.
- Mac'te kilit, uyku, ekran değişiklikleri ve uygulama izinlerinin çalışma esnasında geri alınması davranışları gerçek cihazda doğrulanmalıdır.

## Bir sorun bulursanız
Gerçek kodları, anahtarları veya ekran görüntülerini paylaşmadan adımlarını, macOS sürümünü ve proje sürümünü raporlayın. GitHub deposu yayımlandıktan sonra Security > Report a vulnerability özel kanalını kullanın. Genel issue sayfasında güvenlik açığı exploit ayrıntıları ve hassas veri yayımlamayın.
