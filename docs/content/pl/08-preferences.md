# Ustawienia, aktualizacje i pakiety modeli {#preferences}

## Wygląd i domyślne BBC {#appearance}

Wybierz **Appearance → Light** lub **Appearance → Dark**. Przy pierwszym uruchomieniu domyślny jest ciemny motyw. Zmiana wyglądu zachowuje bieżącą redukcję i zakresy wykresów. Program zapamiętuje motyw oraz geometrię okna.

W aktywnym widoku skanów wybór numeru w **Advanced → BBC for LHC** lub **BBC for RHC** zapisuje jednocześnie domyślny BBC tej polaryzacji dla nowych wpisów. Już dodane archiwa zachowują własny wybór. W nowej konfiguracji domyślne wartości to **BBC 3** dla LHC i **BBC 4** dla RHC. Wyglądem i domyślnymi BBC steruje się w tych menu.

![Menu Appearance z zaznaczoną opcją Dark](../../screenshots/appearance-preference.png)

## Aktualizacje aplikacji {#app-updates}

SSDDR sprawdza stabilne wydania aplikacji przy uruchomieniu, jeśli upłynął odpowiedni czas. Automatyczne sprawdzenia dzieli co najmniej 24 godziny. Program zapisuje czas ostatniego udanego sprawdzenia. Aby sprawdzić ręcznie, użyj **Help → Check for application updates…**. Gdy pojawi się nowsze wydanie, po prawej u góry dostępne jest menu **Updates**. Kliknij główną część przycisku, aby otworzyć stronę wydania, albo strzałkę, aby wybrać aktualizację z menu. Jeśli uruchomienie przeglądarki się nie powiedzie, użyj **Copy link**. Zainstaluj aktualizację tak samo jak wcześniejszy pakiet lub uruchom nowszą kopię źródeł. Pozycja dotycząca modeli otwiera **Model bundles**.

![Komunikat z ręcznego sprawdzania aktualizacji przy błędzie połączenia](../../screenshots/application-update-feedback.png)

![Rozwinięte menu Updates z nowszym wydaniem oraz wersją zainstalowaną i dostępną](../../screenshots/updates-available.png)

## Pakiety modeli {#model-bundles}

Otwórz **Advanced → Model bundles…**, aby zobaczyć aktywny pakiet i jego źródło.

- **Check for updates** wyszukuje zgodne stabilne pakiety. Jeśli pakiet jest dostępny, kliknij **Download and install…**, sprawdź wersję i potwierdź. Przed aktywacją SSDDR sprawdza poprawność pobranego pakietu.
- Do instalacji offline wybierz **Install folder…** lub **Install ZIP…** i potwierdź. Na głównym poziomie pakietu muszą znajdować się `manifest.json`, `scan_annotator.onnx` i `final_scan_annotator.onnx` z kompatybilnego eksportu.
- **Roll back** przywraca poprzedni pakiet, jeśli jest dostępny. **Restore factory** wybiera modele dostarczone z SSDDR. Obie akcje wymagają potwierdzenia. Zapisując informacje o redukcji, odczytaj tożsamość modelu z widoku przeglądu.

![Okno Model bundles z aktywnym pakietem fabrycznym](../../screenshots/model-bundle-management.png)

Polecenie `ssddr --headless models --help` pokazuje lokalne akcje `status`, `install`, `rollback` i `restore-factory`.

## Aktualizacje tablic kalibracyjnych {#table-updates}

W **Advanced → Calibration update settings** opcja **Automatically check for calibration table updates** steruje odświeżaniem w tle. Jeśli dane są dostępne, menu pokazuje ostatnie udane sprawdzenie i czas aktualizacji. Sprawdzanie odbywa się przy uruchomieniu, jeśli nadszedł termin, następnie raz dziennie podczas pracy GUI i co godzinę po niepowodzeniu. Zadanie w tle aktualizuje magazyn tablic na dysku. Współczynniki zastosowane do widm zachowują dotychczasowe wartości. Ustawienie działa niezależnie od **Auto calibration** danego archiwum.

![Ustawienia odświeżania tablic kalibracyjnych w nowym profilu](../../screenshots/calibration-update-preference.png)

## Katalogi użytkownika {#user-directories}

GUI, wiersz poleceń i wydania samodzielne używają tych samych ustawień, tablic i modeli. Plik `preferences.ini` oraz metadane ostatnich obszarów roboczych znajdują się w katalogu konfiguracji. Tablice `caltabs/` i modele `models/` znajdują się w katalogu danych trwałych.

| System | Konfiguracja i dane | Pamięć podręczna |
| --- | --- | --- |
| Linux | Konfiguracja w `~/.config/NCU/ssddr/`, dane w `~/.local/share/NCU/ssddr/` | `~/.cache/NCU/ssddr/` |
| macOS | `~/Library/Application Support/NCU/ssddr/` | `~/Library/Caches/NCU/ssddr/` |
| Windows | `%LOCALAPPDATA%\NCU\ssddr\` | `%LOCALAPPDATA%\NCU\ssddr\Cache\` |

W Linuksie można zmienić katalogi zmiennymi XDG. Pamięć podręczna Astropy, archiwa obserwacji i produkty FITS mają osobne lokalizacje.
