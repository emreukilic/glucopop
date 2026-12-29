<p align="center"><img src="assets/glucopop.png" width="96" alt="GlucoPop"></p>
<h1 align="center">GlucoPop</h1>
<p align="center"><b>Şekerin, her zaman gözünün önünde.</b> · <i>Your glucose, always on top.</i></p>
<p align="center"><b>Emre Kılıç</b> tarafından yapıldı · bir <b>TypeHealthy</b> projesi</p>
<p align="center">Ücretsiz Windows uygulaması: sensör glikozunu masaüstünde her zaman üstte duran küçük bir pencerede, son üç saatin eğrisiyle gösterir; aralık dışına çıkınca renk değiştirir ve bildirim verir.</p>
<p align="center"><img src="docs/pencere.png" width="760" alt="GlucoPop penceresi: açık, koyu, Wizard ve Hero görünümleri"></p>

---

## Türkçe

### Desteklenen sensörler

| Sensör | Nasıl bağlanır | Gereken |
|---|---|---|
| **Dexcom** G6 · G7 · ONE · ONE+ | Dexcom Share | Dexcom uygulamasında *Paylaşım* açık + en az 1 takipçi davet edilmiş; sensörü takan kişinin Dexcom hesabı |
| **FreeStyle Libre** 2 · 2 Plus · 3 · 3 Plus | LibreLinkUp | Libre uygulamasından kendini davet et (Paylaş → Bağlı uygulamalar → LibreLinkUp), o e-postayla LibreLinkUp hesabı aç |
| **Medtrum** TouchCare A6 · A7 · Nano | EasyView | Kendi EasyView hesabın **veya** EasyFollow takipçi hesabı |
| **Medtronic** MiniMed 780G · 770G · Simplera *(deneme)* | CareLink | Kişinin MiniMed Mobile ya da Simplera uygulaması CareLink'e yüklüyor olmalı. Kendi Medtronic hesabınla **veya** davet edildiğin care partner hesabıyla, GlucoPop'un açtığı pencerede Medtronic'in kendi sayfasından giriş yaparsın; şifreni GlucoPop görmez |
| **Eversense** E3 · 365 *(deneme)* | Eversense NOW | Sensörü takan kişinin davet ettiği takipçi hesabı. Yalnızca son değer gelir; eğri, GlucoPop açıkken toplanan değerlerle dolar |
| **Diğer her şey** (LinX/AiDEX, Sibionics GS1, CareSens Air…) | Nightscout | xDrip+ / Juggluco / AAPS / Loop ile bir Nightscout sitesine yükle **veya** xDrip+ yerel web servisi (`http://telefon-ip:17580`) |

> Sibionics bulut girişi yol haritasında.

### Neler yapar

* **Pencere:** değer, ok, değişim ve son üç saatin eğrisi. Üzerine tıklayınca 3, 6, 12 ve 24 saatlik eğri ile özet açılır: ortalama, en düşük, en yüksek, aralıkta geçen süre.
* **Uyarılar:** düşük, yüksek, acil düşük, hızlı düşüş ve yükseliş, veri gelmemesi. Gece için ayrı eşikler. Tepsi menüsünden ertelenebilir; acil düşük ertelenmez.
* **Altı kişiye kadar:** kendin, çocuğun, eşin.
* **Görünüm:** açık, koyu, sistemle aynı; istersen Wizard ve Hero temaları. Acil düşükte pencere her zaman sade kalır.
* **Diller:** Türkçe, İngilizce, Almanca, İspanyolca, Azerbaycanca.

### Kurulum (kullanıcı)

1. [Releases](../../releases) sayfasından **GlucoPop-Setup-x.y.z.exe** indir ve çalıştır (İleri → İleri; "Windows ile başlat" ve masaüstü kısayolu seçenekleri kurulumda sorulur). Kurulum istemeyenler için taşınabilir sürüm de var: **GlucoPop-x.y.z-portable.zip**'i bir klasöre aç, içindeki **GlucoPop.exe**'yi çalıştır.
2. Windows SmartScreen uyarısı çıkarsa *Ek bilgi → Yine de çalıştır* (uygulama imzasız; kod açık, isteyen kendi derleyebilir).
3. Sihirbaz: **Dil → Sensör → Giriş (Bağlantıyı test et) → Uyarılar ve birim → Bitir.**
4. Pencere sağ üstte belirir: sürükle, eğri için tıkla, menü için sağ tıkla. Aynı menü sistem tepsisindeki ikonda da var.

Ayarlar `%APPDATA%\GlucoPop\config.json` içinde; şifreler (Medtronic'te şifre yerine Medtronic'in verdiği oturum anahtarı) Windows Kimlik Bilgisi Yöneticisi'nde saklanır. Eğri için son 24 saatin ölçümleri aynı klasördeki `history.json` dosyasında, yalnızca bu bilgisayarda tutulur.

### Kaynaktan çalıştırma / geliştirme

```bat
git clone https://github.com/emreukilic/glucopop.git
cd glucopop
dev.bat            REM sanal ortam kurar, uygulamayı kaynaktan başlatır
dev.bat check      REM kayıtlı ayarlarla terminalde bağlantı testi
build\build.bat    REM dist\GlucoPop\ klasörü + dist\GlucoPop-Setup-x.y.z.exe üretir (PyInstaller + Inno Setup 6)
```

GitHub'a `v*` etiketi atıldığında Actions otomatik olarak hem kurulum dosyasını hem taşınabilir zip'i derler ve Release'e ekler.

### Lisans

Kaynak kodu [MIT](LICENSE) lisanslıdır. `glucopop/art` klasöründeki **Wizard ve Hero çizimleri bu lisansa dahil değildir**: © Emre Kılıç, tüm hakları saklıdır, yalnızca GlucoPop ile birlikte dağıtılabilir ([ayrıntı](glucopop/art/LICENSE.txt)). Kodu değiştirip dağıtacaksan o klasörü çıkar; uygulama onsuz da çalışır.

### Test edenler aranıyor 🙏

Geliştirici Medtrum kullanıyor; **Dexcom**, **Libre**, **Medtronic**, **Eversense** ve **Nightscout** kaynakları gerçek API cevap örnekleriyle otomatik testlerden geçti ama henüz gerçek hesapla denenmedi. Bu sensörlerden birini kullanıyorsan: kur, "Bağlantıyı test et" sonucunu (çalıştı / hata metni) [Issues](../../issues) sayfasına yaz. Şifre paylaşma; hata metni yeterli.

Medtronic kaynağı yeni. Medtronic hesabında iki adımlı doğrulama açıksa giriş çalışmayabilir; bu durumda da hata metnini yazman çok işe yarar.

### Önemli

* **Tıbbi cihaz değildir.** Değerler resmi uygulamadan gecikmeli gelebilir; tedavi kararından önce mutlaka resmi uygulamayı/cihazı kontrol et.
* **Resmi bir uygulama değildir.** GlucoPop; Dexcom, Abbott, Medtrum, Medtronic, Senseonics, Nightscout projesi ya da başka bir sensör üreticisiyle bağlantılı değildir, onlar tarafından onaylanmamış ve desteklenmemektedir. Ürün ve marka adları sahiplerine aittir; burada yalnızca hangi sensörlerle çalıştığını belirtmek için geçer.
* GlucoPop'un uyarıları, sensörün resmi uygulamasındaki alarmların yerine geçmez; resmi uygulamanın alarmlarını açık tut. Uyarı gelmemesi her şeyin yolunda olduğu anlamına gelmez.
* Kullanılan servislerin resmi bir API'si yoktur; uygulamaların kendi uç noktaları kullanılır (Nightscout / Home Assistant topluluğuyla aynı yöntem). Üretici tarafında değişiklik olursa bir kaynak geçici olarak çalışmayabilir; sorunları *Issues*'a yaz.

---

## English

**GlucoPop** is a free Windows app that shows your sensor glucose in a small always-on-top window with the curve of the last three hours. Click it for 3, 6, 12 or 24 hours and a summary (average, lowest, highest, time in range). It warns you about lows, highs, urgent lows, fast changes and missing data, with separate limits for the night and a snooze that never silences an urgent low. Up to six people; light, dark, Wizard and Hero looks; English, Turkish, German, Spanish and Azerbaijani.

**Sources:** Dexcom Share (G6/G7/ONE), LibreLinkUp (Libre 2/3), Medtrum EasyView (patient or EasyFollow account), Medtronic CareLink (MiniMed 780G/770G, Simplera; your own account or a care-partner one, signed in on Medtronic's own page in a GlucoPop window, so GlucoPop never sees the password; beta), Eversense NOW (E3/365, a follower account; beta), and Nightscout / xDrip+ web service as a universal bridge for everything else (LinX/AiDEX, Sibionics, CareSens…).

**Install:** download `GlucoPop-Setup-x.y.z.exe` from Releases (or the portable `GlucoPop-x.y.z-portable.zip`: unzip it and run `GlucoPop.exe`), run it, follow the wizard (language → sensor → sign-in with *Test connection* → alerts and unit). Settings and the last 24 hours of readings live in `%APPDATA%\GlucoPop` on this computer only, passwords (and the Medtronic session) in Windows Credential Manager.

**Develop:** `dev.bat` runs from source, `dev.bat check` tests the saved connection in a terminal, `build\build.bat` produces the `dist\GlucoPop\` folder and the installer. Tagging `v*` builds and publishes both via GitHub Actions.

**Not a medical device.** Always confirm with your official app or meter before treating.

**Not an official app.** GlucoPop is not affiliated with, endorsed or supported by Dexcom, Abbott, Medtrum, Medtronic, Senseonics, the Nightscout project or any other sensor maker. Product names and trademarks belong to their owners and appear here only to say which sensors GlucoPop works with. GlucoPop's alerts do not replace the alarms in your sensor's official app; keep those on, and don't take a missing alert to mean all is well.

### Credits
Endpoint knowledge comes from the community: [pydexcom](https://github.com/gagebenne/pydexcom), [libre-link-unofficial-api](https://github.com/DRFR0ST/libre-link-unofficial-api), [sapk/medtrum-easyview](https://github.com/sapk/medtrum-easyview), [nl-ruud/nightscout-easyview](https://github.com/nl-ruud/nightscout-easyview), [Nightscout](https://nightscout.github.io/). Medtronic CareLink: the protocol as the open-source community around [xDrip+](https://github.com/NightscoutFoundation/xDrip), the Nightscout bridges and the Home Assistant CareLink integration has documented it; GlucoPop's code for it is its own.

Made by **Emre Kılıç** · a **TypeHealthy** project · Code: [MIT](LICENSE). The Wizard and Hero drawings in `glucopop/art` are not covered by it: © Emre Kılıç, all rights reserved ([details](glucopop/art/LICENSE.txt)).
