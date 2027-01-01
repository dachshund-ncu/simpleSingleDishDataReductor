# Redukcja automatyczna i weryfikacja {#automation}

## Uruchomienie partii {#run-batch}

1. W obszarze roboczym sprawdź **Observing mode** każdego archiwum. Zaznacz nierozpoczęte archiwa i kliknij **Auto reduce selected** albo użyj **Auto reduce all** dla wszystkich dostępnych nierozpoczętych archiwów. Istniejący wynik można poprawić w zachowanej sesji. Aby wysłać rozpoczęty wpis ponownie do kolejki, najpierw użyj **Reset reduction**.
2. W oknie **Automatic reduction (experimental)** sprawdź liczbę obserwacji i katalog wyjściowy FITS u góry. W GUI jest to katalog, z którego uruchomiono SSDDR. Sprawdź **LHC BBC slot** i **RHC BBC slot**. Wybór obowiązuje dla całej partii. Grupuj obserwacje wymagające tych samych numerów BBC.
3. Wybierz ustawienie **Calibration**. **Use each archive's setting** respektuje ustawienie archiwum i wymaga lokalnej tablicy obejmującej datę obserwacji tam, gdzie włączono kalibrację. **Uncalibrated (K)** zachowuje obie polaryzacje w K. **Local tables, require coverage** wymaga prawidłowego współczynnika w zakresie dat tablic. **Local tables, allow endpoints** pozwala użyć najbliższego skrajnego wpisu dla skończonej daty poza zakresem. Brak użytecznej tablicy może przerwać redukcję obserwacji, dla której wybrano wymaganą kalibrację.
4. Sprawdź kryteria selekcji i dopasowania. **Maximum scan Tsys (K)** domyślnie działa w trybie **Automatic by transition**. Przed wywołaniem modelu każda para przechodzi [kontrolę Tsys](#bbc). Dodatni próg obowiązuje dla całej kolejki. Ustaw **0**, aby przywrócić dobór automatyczny. **Minimum spectral span (K)** odrzuca niemal płaskie widma. **Minimum continuum fraction** i **Minimum continuum span** wymagają odpowiedniej liczby próbek sklasyfikowanych jako kontinuum i ich rozpiętości w paśmie. **Scan baseline order**, **Final baseline order** i **Baseline edge exclusion per side (%)** sterują dopasowaniami. **Repair predicted RFI channels** pozwala interpolować w kanałach wskazanych przez model jako zakłócone. **Spectra per batch** ustala liczbę widm na porcję wnioskowania dla jednej obserwacji. Włącz **Force overwrite** tylko w celu zastąpienia istniejących plików. Przed zaznaczeniem **Allow index-wise pairing of different grids** sprawdź [skutki łączenia siatek](#spectral-grids).
5. Kliknij **Start automatic reduction**. Okno pokazuje postęp całej kolejki i aktualnej obserwacji. SSDDR przetwarza archiwa w kolejności kolejki i może kontynuować po błędzie pojedynczego archiwum. **Cancel reduction** zatrzymuje pracę po zakończeniu bieżącego etapu lub porcji. Zapisane pliki FITS pozostają na dysku. Sprawdź stany wierszy i zaznacz wpis z błędem, aby odczytać szczegóły.

Wynik ostatniej kolejki rozdziela sukcesy bez ostrzeżeń, gotowe wyniki z ostrzeżeniami, błędy i anulowania. **Needs review** pokazuje problemy w całym obszarze roboczym. **All observations** przywraca listę. Filtr nie ogranicza **Auto reduce all**. **Review RHC**, **Review LHC** lub **Review issue** otwiera diagnostykę. Sprawdź zastosowany tryb, BBC, odczyty Tsys i limit. Nieudana próba nie tworzy szkicu. Rozpocznij ręcznie od LHC i przejdź do RHC po zatwierdzeniu LHC. Pozostałe produkty zachowują ważność.

![Ustawienia redukcji automatycznej archiwum Cep A z BBC 3 i BBC 4 oraz wynikiem nieskalibrowanym](../../screenshots/automatic-reduction-controls.png)

![Postęp segmentacji podczas redukcji automatycznej Cep A](../../screenshots/automatic-reduction-progress.png)

Cała partia używa jednego [pakietu modeli](#model-bundles) na CPU z ONNX Runtime. SSDDR przygotowuje próbki za pomocą NumPy i wykorzystuje klasy wskazywane przez model do rozpoznania kontinuum, linii i zakłóceń. Tryb frequency-switch segmentuje skany i widmo końcowe. W trybie on-off program segmentuje skany i uśrednia widma bez segmentacji końcowej. Model może przeoczyć słabą linię, pomylić zakłócenie z emisją lub wybrać niewłaściwe kontinuum. **Sprawdź każdy wynik przed użyciem naukowym.** Stan zakończenia oznacza, że plik został zapisany. Ocena poprawności naukowej pozostaje zadaniem użytkownika.

![Zakończona automatyczna redukcja Cep A ze ścieżką zapisanego FITS](../../screenshots/completed-reductions.png)

## Sprawdzenie i poprawianie decyzji modelu {#review-automation}

1. W otwartej sesji zaznacz zakończony wynik automatyczny i kliknij **Review reduction**. Sprawdź obie polaryzacje, kalibrację i ostrzeżenia. Porównaj oczekiwane prędkości linii, szum i przebieg linii bazowej z wykresami.
2. Kliknij **Edit LHC** lub **Edit RHC**. Przejdź przez skany i sprawdź aktualną decyzję, powód odrzucenia, jeśli jest widoczny, **Original proposal** oraz klasyfikację modelu na wykresie. Skorzystaj z legendy i najedź kursorem na szczegóły decyzji, aby sprawdzić użyte przedziały linii bazowej, pominięte brzegi, naprawy RFI i tożsamość modelu.
3. Zmień decyzję przyciskiem **Accept pair**, **Reject pair** lub **Remove from stack**. W razie potrzeby popraw przedziały kontinuum, stopień wielomianu i edycje kanałów. Porównaj klasyfikację z rzeczywistymi próbkami użytymi do dopasowania, zwłaszcza w pobliżu słabych linii i brzegów pasma. Po zmianie danych wpis przechodzi do **In progress**. Samo otwarcie widoku edycji zachowuje poprzedni stan.
4. Kliknij **Review stack**, aby ocenić średnią i w razie potrzeby poprawić widmo. Jeśli zastosowano końcowe dopasowanie modelu, porównaj jego oznaczenia i próbki użyte do dopasowania z widmem. Ponowne uśrednienie na tym samym BBC zachowuje zastosowany współczynnik. Zmiana BBC wymaga nowej średniej i kalibracji. Druga polaryzacja zachowuje opublikowane wartości i dane o ich pochodzeniu do czasu jej edycji.
5. Wybierz **Confirm LHC** lub **Confirm RHC** w każdym zmienionym podsumowaniu. Jeśli zmiany dotyczą obu polaryzacji, potwierdź obie przed zapisem. Sprawdź ścieżkę wyjściową. Poprzedni FITS jest dostępny do czasu poprawnego zapisu nowej wersji.

![Przegląd automatycznej redukcji Cep A. Zbliżenie pokazuje klasyfikację modelu w otoczeniu linii](../../screenshots/automatic-scan-review.png)

## Uruchomienie z wiersza poleceń {#headless}

Redukcja automatyczna wymaga katalogu wyjściowego. Ustaw **Default observing mode** w oknie zadania lub użyj `--mode auto|frequency-switch|on-off`. Jawny wybór w wierszu, także Auto, ma pierwszeństwo. Przykładowo dopisz `--mode frequency-switch --archive-mode second.tar.bz2 auto`, aby rozpoznać tryb drugiego pliku niezależnie. Opcję `--archive-mode PATH MODE` można powtarzać. Raport zawiera decyzję i diagnostykę BBC. Domyślne ustawienia to Auto, BBC 3 i 4, wynik nieskalibrowany oraz ochrona istniejących plików.

```sh
ssddr --headless auto first.tar.bz2 second.tar.bz2 --output-dir ./reduced
ssddr --headless auto --help
```

Użyj `--onoff` dla on-off, `--bbcs LHC RHC` do zmiany numerów BBC, `--calibration table` do wymagania pokrycia daty lub `--calibration endpoint`, aby dopuścić skrajny wpis. Opcji `--allow-grid-mismatch` używaj po sprawdzeniu konsekwencji łączenia kanałów według indeksu. `--force-overwrite` pozwala zastąpić istniejące pliki FITS.

Aby przeprowadzić redukcję bez modelu, podaj archiwum, plik wyjściowy, numery zaakceptowanych par skanów i domknięte zakresy kanałów kontinuum. Numeracja par i kanałów zaczyna się od 1. Plan dotyczy obu polaryzacji. Powtórz `--baseline` dla kilku zakresów. `--factors` przyjmuje współczynniki LHC i RHC w Jy/K. Dobierz pary i zakresy do swojej obserwacji.

```sh
ssddr --headless observation.tar.bz2 output.fits --accept 1 2 --baseline 100 300
ssddr --headless --help
```

W lokalnej kopii repozytorium poprzedź te polecenia przez `uv run --locked --no-sync`. Jeśli po zapisie chcesz mieć dostęp do oznaczeń modelu i edytować decyzje o skanach, uruchom partię w GUI.
