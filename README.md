# Katalog Zdjęć

Aplikacja do automatycznego porządkowania i przeglądania zdjęć.
Sortuje fotografie do folderów **rok / tydzień** na podstawie danych EXIF,
obsługuje import z aparatu, telefonu, USB i kart SD.
Obsługuje formaty JPEG, PNG, TIFF, HEIC, zdjęcia RAW (CR2, CR3, NEF, ARW, DNG i inne)
oraz filmy MP4, MOV, M4V i AVI.

## Pobierz

| Platforma | Plik |
|-----------|------|
| 🪟 Windows 10/11 | [KatalogZdjec_Instalator_v1.1.exe](../../releases/latest) |
| 🐧 Linux x86_64 | [KatalogZdjec-x86_64.AppImage](../../releases/latest) |

---

## Spis treści

1. [Wymagania](#wymagania)
2. [Instalacja — Linux](#instalacja--linux)
3. [Instalacja — Windows](#instalacja--windows)
4. [Pierwsze uruchomienie](#pierwsze-uruchomienie)
5. [Obsługa aplikacji](#obsługa-aplikacji)
6. [Skróty klawiszowe](#skróty-klawiszowe)
7. [Odinstalowanie](#odinstalowanie)

---

## Wymagania

| System   | Minimalna wersja       |
|----------|------------------------|
| Python   | 3.8 lub nowszy         |
| PyQt5    | 5.15 lub nowszy        |
| Pillow   | 10.0 lub nowszy        |
| exifread | 3.0 lub nowszy         |
| pillow-heif | 0.16 lub nowszy     |
| Send2Trash | 1.8 lub nowszy       |

---

## Instalacja — Linux

### Metoda automatyczna (zalecana)

1. Otwórz terminal w folderze z aplikacją.
2. Nadaj uprawnienia i uruchom instalator:

```bash
chmod +x install_linux.sh
bash install_linux.sh
```

Instalator automatycznie:
- sprawdzi wersję Pythona,
- zainstaluje brakujące pakiety (apt/pip),
- skopiuje pliki do `~/.local/share/katalog-zdjec/`,
- doda skrót do menu aplikacji oraz polecenie `katalog-zdjec` w terminalu.

### Metoda ręczna

```bash
# 1. Zainstaluj zależności systemowe
sudo apt update
sudo apt install python3 python3-pip python3-pyqt5 python3-pil

# 2. Zainstaluj pakiety pip
pip3 install --user -r requirements.txt

# 3. Uruchom aplikację
python3 main.py
```

---

## Instalacja — Windows

### Krok 1 — Zainstaluj Python 3

Pobierz Python 3.x z oficjalnej strony: **https://www.python.org/downloads/**

> **Ważne:** podczas instalacji zaznacz opcję „**Add Python to PATH**".

### Krok 2 — Zbuduj plik EXE

1. Kliknij dwukrotnie plik **`build_windows.bat`**.
2. Skrypt automatycznie:
   - zainstaluje zależności z `requirements.txt` oraz PyInstaller,
   - skompiluje aplikację do folderu `dist\KatalogZdjec\`,
   - opcjonalnie zbuduje instalator `.exe` (jeśli zainstalowano Inno Setup).

### Krok 3 — Uruchom lub zainstaluj

**Wersja przenośna (bez instalacji):**
```
dist\KatalogZdjec\KatalogZdjec.exe
```

**Instalator Windows** (wymaga Inno Setup 6.x — https://jrsoftware.org/isinfo.php):
```
dist\installer\KatalogZdjec_Instalator_v1.1.exe
```
Uruchom plik instalatora i postępuj zgodnie z instrukcjami kreatora.

---

## Pierwsze uruchomienie

1. Po uruchomieniu aplikacja zapyta o **folder katalogu** — wskaż dowolny folder na dysku, w którym chcesz przechowywać posortowane zdjęcia.
2. Aplikacja automatycznie przeskanuje wskazany folder i wypełni bazę danych.
3. Wybrany folder jest zapamiętywany — przy kolejnym uruchomieniu otworzy się automatycznie.

---

## Obsługa aplikacji

### Panel lewy — drzewo

- Trzy widoki: **Tygodnie**, **Miesiące**, **Wydarzenia** (nowe wydarzenie po ponad dobie przerwy).
- Kliknij rok, tydzień, miesiąc lub wydarzenie, aby zobaczyć zdjęcia.
- Menu pod prawym przyciskiem usuwa zdjęcia z danej grupy (inne pliki w folderach zostają).

### Porządkowanie

**„Porządkuj zdjęcia…”** pokazuje listę „skąd → dokąd”, a po akceptacji **przenosi** pliki do
folderów `RRRR/Wnn`. Operację można cofnąć (`Ctrl+Z`). Pliki towarzyszące (np. `.xmp`, `.aae`)
nie są przenoszone.

### Wyszukiwanie i filtry

Pole szukania (nazwa, folder, tag) oraz filtry: aparat, zdjęcia/filmy, GPS, ulubione, zakres dat.
Działają na całym katalogu.

### Siatka miniatur

- Dwuklik lub `Enter` otwiera podgląd.
- `Ctrl`/`Shift` + klik zaznacza wiele plików: można je usunąć, obrócić, wyeksportować,
  oznaczyć tagami lub jako ulubione (★).

### Przeglądarka

Strzałki zmieniają zdjęcie, kółko myszy powiększa, `0` dopasowuje do okna.
Filmy (▶) otwierają się w systemowym odtwarzaczu.

### Usuwanie i cofanie

Usunięte pliki trafiają do kosza katalogu (folder `.kosz`), skąd przywraca je `Ctrl+Z`.
**Edycja → Opróżnij kosz katalogu** przenosi je do Kosza systemowego.

### Import

Import z urządzenia (`Ctrl+I`) lub wybranych plików (`Ctrl+Shift+I`) kopiuje pliki do folderu
`Import`, a potem przenosi **tylko te nowe** do folderów rok/tydzień.
Duplikaty są rozpoznawane po zawartości (SHA-256), nie po nazwie.
W Windows telefon podłączony w trybie MTP nie jest wykrywany — skopiuj zdjęcia na dysk i wskaż folder.

**Narzędzia → Znajdź duplikaty** pokazuje identyczne pliki i zaznacza nadmiarowe kopie.

### Baza katalogu

Plik `.photo_catalog.db` w folderze katalogu. Przy pierwszym uruchomieniu nowej wersji
powstaje jego kopia `.photo_catalog.db.bak`. Ścieżki są względne, więc katalog można przenosić.
Zmiana nazwy lub folderu pliku poza aplikacją kasuje jego tagi i ulubione.

### Wygląd

**Widok → Jasny / Ciemny interfejs**. Wybór jest zapamiętywany.

---

## Skróty klawiszowe

| Skrót | Działanie |
|---|---|
| `Ctrl+O` | Otwórz folder katalogu |
| `F5` | Skanuj ponownie (tylko nowe i zmienione pliki) |
| `Ctrl+I` / `Ctrl+Shift+I` | Import z urządzenia / wybranych plików |
| `Ctrl+E` | Eksportuj zaznaczone |
| `Ctrl+Z` | Cofnij usunięcie lub przeniesienie |
| `Delete` | Usuń zaznaczone |
| `Ctrl+D` | Ulubione |
| `Ctrl+T` | Dodaj tagi |
| `Ctrl+L` / `Ctrl+R` | Obróć w lewo / prawo |
| `←` `→`, `+` `−`, `0`, `F` | W przeglądarce: nawigacja, zoom, dopasuj, ulubione |
| `Ctrl+Q` | Zakończ |

---

## Testy

```bash
pip install -r requirements.txt
python -m pytest tests
```

---

## Odinstalowanie

### Linux

```bash
bash install_linux.sh --uninstall
```

Usuwa pliki aplikacji, skrypt uruchamiający i wpis w menu.
Folder katalogu ze zdjęciami **nie jest usuwany**.

### Windows

Otwórz **Panel sterowania → Programy → Odinstaluj program** i wybierz „Katalog Zdjęć".
Folder katalogu ze zdjęciami **nie jest usuwany**.

---

## Autor

**Marek Zettel** — <https://zetmar.net.pl>
