# Wyniki i eksport {#export}

## Osie widmowe i łączenie polaryzacji {#spectral-grids}

Widok końcowy wyświetla LHC, RHC, I i V. Osobne redukcje, podsumowania i krzywe LHC oraz RHC używają siatek właściwych dla własnych BBC. Prędkość w konwencji radiowej wynika z przesunięcia częstotliwości względem częstotliwości spoczynkowej przejścia. Niższa częstotliwość odpowiada dodatniej prędkości oddalania. Czytnik dostarcza poprawkę do lokalnego standardu spoczynku (LSR).

SSDDR łączy próbki o tych samych indeksach kanałów na **siatce odniesienia LHC**.

- **Stokes I = (LHC + RHC) / 2**
- **Stokes V = (RHC − LHC) / 2**

Dla tych samych widm kołowych amplituda V i obliczone z niego RMS są o połowę mniejsze niż w starszych wersjach SSDDR, które wyświetlały `RHC − LHC`. Kolumny FITS nadal zawierają oba widma polaryzacji kołowej.

Porównując V z inną redukcją, uwzględnij znak i normalizację używaną przez SSDDR. Jeśli siatki mają równą długość, lecz inne współrzędne, redukcja ręczna wyświetli ostrzeżenie i nadal pozwoli zapisać FITS. W redukcji automatycznej trzeba wówczas zaznaczyć **Allow index-wise pairing of different grids**. Łączenie według indeksu zachowuje pierwotną kolejność i nie wyrównuje częstotliwości ani prędkości, nie przesuwa i nie próbkuje ponownie widm. Przesunięcie linii może wytworzyć strukturę w widmie różnicowym. Sprawdź osobne siatki i wybieraj zgodne BBC do pomiarów polaryzacji. Różna liczba kanałów lub połączenie K z Jy uniemożliwia połączenie i eksport FITS. Widma pojedynczych polaryzacji pozostają dostępne do oceny.

![Widma końcowe Cep A w K na osi prędkości radiowej LSR. Najsilniejsza składowa występuje w pobliżu −2,4 km/s. Zrzut pokazuje wcześniejszą skalę V.](../../screenshots/combined-polarization-view.png)

## Pliki FITS, ścieżki i poprawki {#fits-export}

- **Confirm RHC** przy pierwszym zakończeniu RHC zapisuje FITS z LHC (`Pol 1`) i RHC (`Pol 2`). Widok końcowy oblicza I i V z tej pary. Wspólne osie FITS używają siatki LHC. Nagłówek przechowuje częstotliwości spoczynkowe, granice częstotliwości i prędkości oraz informacje o kalibracji każdej polaryzacji. `HIERARCH GRIDMATCH` zapisuje, czy siatki są zgodne. Jeśli się różnią, wpisy HISTORY wskazują siatkę odniesienia i opisują sposób łączenia kanałów.
- Domyślna nazwa to `<źródło>_<MJD-bez-kropki>.fits`. MJD jest zapisywana po zaokrągleniu do czterech miejsc po kropce, z końcowymi zerami. Dla źródła `target` i MJD `60000.1200` plik nazywa się `target_600001200.fits`. Pierwszy zapis ręczny i partie z GUI domyślnie używają katalogu uruchomienia SSDDR. **Choose FITS destination…** zmienia ścieżkę w podsumowaniu RHC lub podsumowaniu poprawianego wyniku.
- Przy kolizji ścieżek w redukcji ręcznej są dostępne **Choose another destination…**, **Replace existing file** i **Cancel**. Poprawka ręcznego wyniku może zastąpić własny FITS w poprzednim miejscu. Bez **Force overwrite** w partii ścieżkę zachowuje pierwszy prawidłowo zapisany wynik, po włączeniu tej opcji właścicielem ścieżki zostaje ostatni prawidłowo zapisany wynik. Archiwa wejściowe są chronione.
- Aby poprawić zakończony wynik, użyj **Review reduction** i **Edit LHC** lub **Edit RHC**. Potwierdź zmienione podsumowania przyciskiem **Confirm LHC** lub **Confirm RHC**. Domyślna pozostaje poprzednia ścieżka. Jeżeli inny wpis zastąpił plik, lecz sesja nadal zawiera wynik, ponownie go otwórz i użyj **Publish FITS…**, aby zapisać go gdzie indziej albo świadomie zastąpić plik.
- Aby opuścić widok końcowy i zachować wynik w obszarze roboczym, użyj **End data reduction**, **Back to workspace** lub klawisza **P**. **Advanced → Save scans to json** zapisuje połączone skany dla wszystkich BBC. **Save to JSON** w podsumowaniu zapisuje próbki aktualnego widma wybranej polaryzacji.

W nagłówku widmowym FITS przyrostek `1` oznacza LHC, a `2` oznacza RHC. Na przykład `FREQ1` to częstotliwość spoczynkowa LHC w Hz, `FRQ_MIN1` i `FRQ_MAX1` to jej granice częstotliwości w MHz, a `VEL_MIN1` i `VEL_MAX1` to granice prędkości w km/s. `CALCOEF1` zawiera zastosowany współczynnik w Jy/K, a `CALMETH1` określa metodę. Przy kalibracji z tablicy zapisywane są też identyfikator i wersja zestawu tablic, MJD obserwacji oraz epoki użytych wpisów.

Dla pełnego pasma o N kanałach odstęp częstotliwości między kanałami to nominalna szerokość pasma podzielona przez N. Opcjonalna tabela `RT4TUNE` zapisuje parametry strojenia przyjętych par. Nie wprowadzaj ponownie poprawki dopplerowskiej ani korekty wstęgi bocznej.

## Odczyt pliku FITS w RT4SV++ {#rt4sv}

1. Odczytaj ścieżkę w polu **Exported FITS** w widoku końcowym SSDDR.
2. W razie potrzeby [zainstaluj RT4SV++](#rt4sv-install) i uruchom program. Na ekranie powitalnym wybierz **Get started → Open FITS files…** i wskaż plik. Możesz także użyć polecenia `rt4sv++ /path/to/observation.fits`. [Instrukcja RT4SV++](https://github.com/dachshund-ncu/rt4svpp#usage)
3. Sprawdź źródło, skalę prędkości i jednostkę amplitudy. Przy różniących się siatkach uwzględnij ostrzeżenia SSDDR i sprawdź metadane obu polaryzacji przed interpretacją I lub V.
