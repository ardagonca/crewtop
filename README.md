<p align="center"><img src="docs/logo.svg" alt="crewtop mascot" width="330"></p>

# crewtop

Claude Code ajanlarını canlı izleyebildiğin ve içinden onlara mesaj yazabildiğin btop görünümlü bir TUI. Python 3.11+ ve Textual; tmux/pty/WSL gerekmez.

![crewtop opening](docs/splash.gif)

## Ekran görüntüleri

![crewtop](docs/main.png)

| Komut menüsü | Kurulum ekranı |
|---|---|
| ![commands](docs/commands.png) | ![setup](docs/setup.png) |

## Kurulum

```
pip install -e .
crewtop setup      # ilk kurulum: claude / agy / codex kontrolü, kurulum ve giriş
crewtop            # gerçek ajanlar (claude PATH'te olmalı)
crewtop --demo     # sahte ajanlar, claude çağrılmaz, hiçbir şey kaydedilmez
```

Test için: `pip install -e ".[test]"` sonra `pytest`.

## Manager + alt ajanlar

`F3` ya da `/manager` ile bir **manager** oluştur: agy (varsayılan) ya da codex ile çalışır, Claude manager olamaz. Kısıtlı tool'larla açılır, kod okumaz/yazmaz; sadece planlar, ajanları başlatır ve sonucu sana özetler. Sen **düz bir mesaj** yazarsın, işi alt ajanlara o dağıtır:

```
auth modülünü refactor et ve parser için test yaz      → manager'a gider
```

Manager, cevabının içine bir ```` ```crewtop ```` JSON bloğu koyar; crewtop bloğu çalıştırır:

```json
[{"do":"spawn","name":"refactor","backend":"claude","model":"haiku","task":"..."},
 {"do":"spawn","name":"tests","backend":"agy","model":"gemini-helium-low","task":"..."},
 {"do":"send","to":"refactor","text":"..."}, {"do":"stop","name":"tests"}]
```

Token'ı optimize eden kurallar (manager'ın prompt'unda ve crewtop'un kodunda):

- Manager'a `agy models` listesi verilir; **en ucuz yeterli modeli** seçmesi söylenir (önce agy, sonra codex; Claude yalnızca sen istersen).
- **Alt ajanlarda opus yasak**, sandbox'sız modlar (`bypass`, codex `full-auto`) yok (otomatik `acceptEdits` / `auto` / `workspace-write`'a düşer), en fazla 6 alt ajan, klasör manager'ın klasörünün dışına çıkamaz.
- Boştaki ajanı `send` ile yeniden kullanması, görevleri kısa ve kendi içinde tam yazması, bağımsız işleri paralel çalıştırması istenir.
- **Tek toplu rapor:** alt ajanlar bitince manager'a *bir* `[crewtop raporu]` gider (her ajanın cevabı + token/maliyet + genel toplam). Her ajan için ayrı manager turu harcanmaz.
- Sen yazmadan en fazla 12 otomatik manager turu (hata bildirimleri dahil); sonra durur ve seni bekler.
- Claude alt ajanları `--strict-mcp-config` ile açılır: MCP tool'ların yüklenmez (turlar yaklaşık 10x ucuz). Kendi oluşturduğun düz ajanlar bundan etkilenmez.

## Sınırlar: token tavanı ve worktree

- `/budget 500k` (ya da `2m`, `off`): crewtop açıldığından beri harcanan toplam token (cache okumaları dahil) bu sayıya ulaşınca **otomatik** manager işleri durur. Çalışmakta olan ajanlar kesilmez, senin yazdığın mesajlar gider.
- `/eco on|off`: az token harcar. En fazla 3 alt ajan ve 4 otomatik tur; manager %20'de sıkışır; context'i büyüyen alt ajan, önceki ajanların bıraktığı kısa proje notuyla temiz oturumda başlar (`~/.crewtop/notes/`). Raporlar kısalır.
- `/worktree on`: manager'ın açtığı her yeni alt ajan kendi `git worktree`'sinde ve `crewtop/...` branch'inde çalışır (`~/.crewtop/worktrees/`). Commit'lenmemiş değişikliklerin orada **görünmez**; sonuçları kendin inceleyip birleştirirsin, hiçbir şey otomatik silinmez.
- Bu ayarlar `~/.crewtop/limits.json` içinde saklanır. Aynı dosyada `"context_windows": {"gemini": 1000000}` ile context penceresini (varsayılan 200k) model bazında değiştirebilirsin; otomatik compact yüzdesi buna göre hesaplanır.

Alt ajanlar kartlarda `↳manager` etiketiyle görünür, manager `♛` ile. `/rm done` biten alt ajanları listeden siler.

## Kullanım: tek emir kutusu, hepsi ekranda

Ajan seçmezsin. Alttaki **tek kutuya** emir yazarsın, Enter gönderir (Shift+Enter / Ctrl+J yeni satır):

```
@api-refactor testleri düzelt        → sadece o ajana
@docs @test-writer README'yi bitir   → birden fazla ajana
hepiniz durumu raporlayın            → @ yok: manager varsa ona, yoksa HERKESE
@all durumu raporlayın               → hepsine
```

`@isim` baştan yazılan bir önek de yeter (`@api` → `api-refactor`, tek eşleşme varsa). Bir karta tıklarsan kutuya `@isim ` yazılır.

Ekran (Tokyo Night temalı, VS Code düzeni):

- **Sol, `explorer`:** dosya ağacı. Git durumu (`M` değişti, `U` yeni, `D` silindi) ve bir ajanın yazdığı dosyalarda `✎`.
- **Orta, editör:** sekmeli (tıkla, `×` kapatır), satır numaralı, syntax highlight'lı (`vscode_dark`), breadcrumb'lı.
- **Sağ üst, `agents`:** her ajan için kart: durum, backend/model, **görev**, **şimdi** (çalışan tool ya da yazdığı son metin), ctx çubuğu, token, maliyet, sparkline, sıradaki mesaj sayısı.
- **Sağ alt, canlı akış:** tüm ajanların yazdıkları ve tool çağrıları (`[isim]` etiketli, tool'lar tıklayınca açılır).
- **Alt (btop esinli):** toplam output tok/s grafiği, token kırılımı, ajan başına token.
- **Durum çubuğu (VS Code gibi):** ajan sayısı, imleç satır/sütun, dil, kaydedilmedi işareti, "✎ ajan düzenledi".

## Editör

| Tuş | İşlev |
|---|---|
| `Ctrl+P` | hızlı dosya aç (fuzzy) |
| `Ctrl+F` | dosyada bul (Enter: sonraki, sona gelince başa sarar) |
| `Ctrl+G` | satıra git |
| `Ctrl+S` | kaydet |
| `Ctrl+W` | sekmeyi kapat (kaydedilmemişse ilk basış uyarır, ikincisi kapatır) |
| `Ctrl+B` | explorer aç/kapat |
| `Ctrl+D` | ajanın son değişikliğinin diff'i (önce / sonra) |
| `Tab` / `→` | soluk görünen tamamlama önerisini kabul et (dosyadaki kelimelerden) |
| `Enter` | yeni satır; girintiyi korur, `:` `{` `[` `(` sonrası bir seviye artırır |
| `F7` | düzen: normal → ajanlar geniş → sadece editör |

Bir ajan dosya yazınca (`claude`: `Write`/`Edit`/`MultiEdit`, `agy`: `write_file` ...) tool çalışmadan önce dosyanın anlık görüntüsü alınır, sonra dosya sekmede açılır, sekmede `✎ isim` görünür ve `Ctrl+D` önce/sonra farkını gösterir. O dosyada **kaydedilmemiş bir şey yazıyorsan ajan senin yazdığını ezmez**, uyarı verir.

Kaydederken dosyanın satır sonu (LF/CRLF) korunur. Dosya sen açtıktan sonra diskte değiştiyse ilk `Ctrl+S` uyarır, ikincisi üzerine yazar. Açık dosya dışarıda değişirse (shell, git) ve sende kaydedilmemiş bir şey yoksa kendiliğinden yenilenir.

## Dashboard (`F4`, abtop tarzı)

![dashboard](docs/dashboard.png)

- **context:** tahmini output hızı (yalnızca metin; tool çağrısı token'ları sayılmaz) ve context'i en dolu 4 ajan.
- **quota:** 5 saatlik / 7 günlük kullanım. Claude: ajanın turunda gelen `rate_limit_event` (ilk turdan önce "veri yok"). Gemini: `agy usage`, 30 sn'de bir.
- **tokens / projects / sessions:** seçili ajanın token'ları, klasörlerin git durumu, tüm ajanlar.
- **seçili ajan:** alt ajanları ve tool timeline'ı. Seçmek için `Alt+↑/↓` ya da satıra tıkla.

## Görünüm

Arka plan çizilmez, terminalinki görünür: Windows Terminal'de Ayarlar → profil → Görünüm → arka plan opaklığı. 42 satırdan kısa pencerede alt grafikler, 100 sütundan dar pencerede explorer gizlenir.

Komutlar (kutuya yaz; `@isim` ve `/komut` için Tab tamamlar): `/manager`, `/new`, `/stop isim|all`, `/resume isim|all`, `/mode isim mod`, `/rm isim|done`, `/open yol`, `/clear`, `/code`, `/help`.
Kısayollar: `F1` yardım · `F2` yeni ajan · `F3` manager · `F4` dashboard · `F7` düzen · `Ctrl+Q` çık.

Emir kutusunda `↑` / `↓` önceki emirleri getirir. Bilinmeyen bir `/komut` ajanlara gönderilmez; ajanın kendi komutuysa `@isim /komut` yaz.

**İzin bekleyen ajan (`waiting`):** `F8` (ya da `/allow isim`) izni bir basamak yükseltir ve ajanı kaldığı yerden devam ettirir. Sandbox'sız modlara hiç çıkmaz; elle seçmek için `/mode isim mod`.

**Bildirim:** ajan izin beklediğinde, hata verdiğinde ya da uzun bir iş bittiğinde terminal zili çalar, Windows'ta bildirim çıkar. `/notify off` kapatır, `/notify test` dener.

**Çıkış:** kaydedilmemiş dosya ya da çalışan ajan varsa ilk `Ctrl+Q` uyarır, ikincisi çıkar. Ajan durunca başlattığı komutlar da (sunucu, test) sonlanır.

**Projeler:** her ajan, crewtop'un açıldığı klasöre aittir; başka klasörde açınca yüklenmez. Eski sürümlerin kayıtları kendi çalışma klasörüne göre eşleşir.

Ajan çalışırken gelen mesaj sıraya girer (kartta `⏳ n sırada`). Oturumlar `~/.crewtop/<id>.json` altında saklanır; tekrar açınca ajanlar `stopped` gelir, ilk mesajda ya da `/resume` ile `--resume` / `--conversation` ile devam eder. `@` olmadan yazılan mesaj durdurulmuş ajanları da başlatır.

Durumlar: `working`, `waiting` (izin gerekiyor), `idle`, `error`, `stopped`.

## Backend'ler: `claude`, `agy` ve `codex`

Her ajan bir backend seçer (F2 penceresindeki `backend`):

| | claude | agy (Antigravity CLI) |
|---|---|---|
| komut | `claude -p --input-format stream-json ...` | `agy -p= --input-format stream-json --output-format stream-json` |
| resume | `--resume <session_id>` | `--conversation <id>` |
| modlar | `manual`, `acceptEdits`, `auto`, `plan`, `dontAsk`, `bypassPermissions` | `auto`, `accept-edits`, `plan`, `bypass` (= `--dangerously-skip-permissions`) |
| maliyet | `total_cost_usd` | yok (`n/a`) |

`agy -p` tek başına bir sonraki flag'i prompt sanır, bu yüzden `-p=` kullanılır. Headless modda izin sorulamaz: `agy`'de `accept-edits` ile shell komutu otomatik reddedilir ve ajan `waiting` görünür; komut çalıştırtacaksan `auto` seç.

`codex` (OpenAI Codex CLI): her tur `codex exec --json`, devamı `codex exec resume <thread>`. Modlar: `workspace-write`, `read-only`, `full-auto` (sandbox yok; yalnızca senin elle açtığın ajanlarda).

## Skill'ler

Skill = tekrar kullanılabilir ajan şablonu (backend, model, mod ve rol prompt'u). Hazır olanlar: `review`, `test`, `explain`.

- **F2 penceresinde** `skill` seç: backend/model/mod otomatik dolar, rol prompt'u ajanın ilk mesajı olur. İsim boşsa skill adı kullanılır.
- **Herhangi bir emirde** `@docs /review auth.py'yi kontrol et` yaz: skill prompt'u + görevin ajana gider, ekranda sadece yazdığın görünür. `@` olmazsa skill herkese gider.
- **Kendi skill'in:** `~/.crewtop/skills/<isim>.json`

```json
{"description": "kısa açıklama", "prompt": "rol/talimat", "backend": "agy", "model": "gemini-4-neon-high", "permission_mode": "auto"}
```

## Yeni backend eklemek

`crewtop/adapters.py` içindeki `AgentAdapter`'ı (`start`, `send`, `stop`, `running`) implement et ve `Event` (`init`, `ctx`, `text`, `tool_use`, `tool_result`, `result`, `exit`) üret. `ClaudeCodeAdapter` ve `DemoAdapter` örnek.

## Bilinen sınırlar

- `claude -p` etkileşimli permission sorusu sormaz; izin gerektiren tool reddedilir ve `waiting` olarak görünür. Onay için `--permission-mode` (örn. `acceptEdits`) seç.
- `total_cost_usd` oturum boyunca kümülatif kabul edilir; token'lar turn başına toplanır.

## Web arayüzü

`pip install -e ".[web]"` sonrasında üç yol var:

- **TUI içinden:** `crewtop` paneli kendiliğinden açar (8000 doluysa sonraki boş port), adres akışta yazar, `F6` tarayıcıda açar. Aynı ajanları gösterir. Kapatmak için `--no-web`.
- **Sadece web:** `crewtop --web [--port 8000] [--no-open] [--demo]`. Her zaman `127.0.0.1`'e bağlanır ve token ister.
- **Terminalin tarayıcı kopyası:** `crewtop --web-tui [--host 127.0.0.1] [--port 8000]`. Burada token yok: **host/porta erişebilen herkes bu makinede komut çalıştırabilir.** `127.0.0.1`'de bırak, uzaktan erişim için SSH tüneli kullan.
