# Instalacja i uruchomienie {#installation}

## Instalatory wydania {#installers}

Wydanie SSDDR 1.30 udostępnia pakiety dla Ubuntu i Fedory na x86-64 oraz obrazy dysków dla macOS na Apple Silicon i Intelu. Według stanu na 6 grudnia 2026 r. wydanie nie zawiera instalatora dla Windows. Windows x86-64 jest celem kompilacji, dla którego weryfikacja pozostaje nierozwiązana. Użytkownicy Windows mogą wypróbować uruchomienie z kodu źródłowego opisane poniżej. [Wydanie SSDDR 1.30 i pliki do pobrania](https://github.com/dachshund-ncu/simpleSingleDishDataReductor/releases/tag/v1.30)

| System | Pakiet | Instalacja |
| --- | --- | --- |
| Ubuntu 22.04, 24.04 lub 26.04, x86-64 | Odpowiedni `*-ubuntu*-amd64.deb` | Uruchom `sudo apt install ./downloaded-file.deb`, podstawiając rzeczywistą nazwę pliku. |
| Fedora 44 lub 45, x86-64 | Odpowiedni `*.fc44.x86_64.rpm` lub `*.fc45.x86_64.rpm` | Uruchom `sudo dnf install ./downloaded-file.rpm`. |
| macOS 15 lub nowszy | `*-macos-arm64.dmg` dla Apple Silicon lub `*-macos-x86_64.dmg` dla Intela | Otwórz obraz dysku i przenieś SSDDR do **Applications**. |

Aplikacja dla macOS ma podpis ad hoc. Jeśli Gatekeeper blokuje pierwsze uruchomienie SSDDR, użyj **System Settings → Privacy & Security → Open Anyway**, jeśli macOS udostępnia tę opcję.

W Linuksie uruchom **Simple Single Dish Data Reductor** z menu aplikacji lub wpisz `ssddr` w terminalu. W macOS otwórz SSDDR w **Applications**. Plik wykonywalny to `/Applications/SSDDR.app/Contents/MacOS/ssddr`. Aby zaktualizować program, zainstaluj nowszy pakiet lub podmień aplikację. Aby odinstalować program, użyj `sudo apt remove ssddr`, `sudo dnf remove ssddr` albo przenieś aplikację macOS do Kosza. Ustawienia, dane astronomiczne i wyeksportowane wyniki znajdują się poza katalogiem programu.

## Uruchomienie z kodu źródłowego {#source-install}

Otwórz lokalną kopię repozytorium w wersji, której chcesz użyć. Zainstaluj Git LFS i uv 0.11.7. SSDDR wymaga Pythona 3.11 lub nowszego, a repozytorium domyślnie wybiera Pythona 3.12. W katalogu repozytorium wykonaj poniższe polecenia. [Repozytorium SSDDR](https://github.com/dachshund-ncu/simpleSingleDishDataReductor)

```sh
git lfs install
git lfs pull
export UV_GIT_LFS=true
uv sync --locked
uv run --locked --no-sync ssddr --version
uv run --locked --no-sync ssddr
```

W PowerShell ustaw zmienną za pomocą `$env:UV_GIT_LFS = "true"`. Polecenie `ssddr observation.tar.bz2` od razu otwiera pojedyncze archiwum. Podanie kilku ścieżek dodaje archiwa do obszaru roboczego. Dodaj `--onoff` dla obserwacji w trybie on-off i `--nocal`, aby początkowo wyłączyć automatyczną kalibrację strumienia. Przy pracy z kodem źródłowym poprzedź `ssddr` poleceniem `uv run --locked --no-sync`.

W Linuksie po przygotowaniu Git LFS możesz też zainstalować aplikację i wpis w menu za pomocą `./scripts/ssddr-desktop install`. Uruchom `./scripts/ssddr-desktop update` z nowszej kopii repozytorium, aby zaktualizować program, albo `./scripts/ssddr-desktop uninstall`, aby usunąć tę instalację.

## Pierwsze uruchomienie i praca offline {#offline}

Po instalacji program otwiera pusty **Observation workspace**. Przy pierwszym odczycie archiwum może pobrać dane referencyjne używane do obliczenia poprawek pozycji i prędkości. Przed przejściem do pracy offline przygotuj pamięć podręczną Astropy z dostępem do sieci na tym samym koncie systemowym, z którego uruchamiasz SSDDR.

```sh
ssddr --headless prepare-astronomy
```

W repozytorium użyj `uv run --locked --no-sync ssddr --headless prepare-astronomy`. W razie potrzeby podstaw ścieżkę do zainstalowanego pliku wykonywalnego. Polecenie zapisuje dane orientacji Ziemi IERS B i efemerydę JPL DE430, łącznie około 115 MiB. Po powodzeniu wyświetla `IERS B and JPL DE430 are available in the Astropy cache.` Przed odłączeniem sieci przetestuj odczyt przykładowego archiwum.

Po przygotowaniu pamięci podręcznej możesz wyłączyć dostęp Astropy do sieci, dopisując następujące ustawienia w konfiguracji Astropy użytkownika.

```ini
[utils.data]
allow_internet = False

[utils.iers.iers]
auto_download = False
```

Tablice kalibracyjne mają [osobny magazyn](#calibration-tables). Pobierz lub zaimportuj odpowiednie tablice przed pracą offline albo redukuj dane w K. Modele fabryczne są częścią SSDDR i działają offline.

![Pusty obszar Observation workspace przy pierwszym uruchomieniu](../../screenshots/welcome.png)

## Instalacja opcjonalnego programu RT4SV++ {#rt4sv-install}

RT4SV++ jest zalecany do wizualizacji i analizy zredukowanych widm FITS zapisanych przez SSDDR. SSDDR działa samodzielnie. RT4SV++ ma własne pakiety. Wydanie 1.53 udostępnia przenośne archiwum ZIP dla Windows, podczas gdy SSDDR 1.30 nie ma instalatora dla tego systemu. Wybierz pakiet odpowiedni dla swojego systemu na stronie [oficjalnych wydań RT4SV++ w GitHubie](https://github.com/dachshund-ncu/rt4svpp/releases). [Wydanie RT4SV++ 1.53](https://github.com/dachshund-ncu/rt4svpp/releases/tag/v1.53)

| System | Pobranie i uruchomienie |
| --- | --- |
| Ubuntu 22.04, 24.04 lub 26.04, x86-64 | Pobierz odpowiedni pakiet `.deb`. W katalogu pobierania wykonaj `sudo apt install ./package.deb`, podstawiając właściwą nazwę pliku. Otwórz **RT4SV++** z menu aplikacji lub wpisz `rt4sv++`. |
| Fedora 44 lub 45, x86-64 | Pobierz odpowiedni pakiet `.rpm`. W katalogu pobierania wykonaj `sudo dnf install ./package.rpm`, podstawiając właściwą nazwę pliku. Otwórz **RT4SV++** z menu aplikacji lub wpisz `rt4sv++`. |
| macOS, Apple Silicon lub Intel | Otwórz obraz `macos-arm64.dmg` dla Apple Silicon lub `macos-x86_64.dmg` dla Intela. Przenieś **RT4SV++** do **Applications** i uruchom program z tego katalogu. Aplikacja ma podpis ad hoc. Jeśli Gatekeeper blokuje pierwsze uruchomienie, użyj **System Settings → Privacy & Security → Open Anyway**, jeśli ta opcja jest dostępna. |
| Windows 10 (1903 lub nowszy) lub Windows 11, x86-64 | Rozpakuj całe archiwum `windows-x86_64.zip` do katalogu z prawem zapisu. W rozpakowanym katalogu kliknij dwukrotnie `rt4sv++.exe`. Zachowaj plik wykonywalny razem z dostarczonymi bibliotekami i wtyczkami Qt. |

Po zapisaniu FITS w SSDDR skopiuj ścieżkę z pola **Exported FITS**. Na ekranie powitalnym RT4SV++ wybierz **Get started → Open FITS files…** i wskaż plik. W rozdziale [FITS i RT4SV++](#rt4sv) znajdziesz informacje o tym, co sprawdzić po otwarciu widma.
