# Skrócony przewodnik {#reference}

## Lista kontrolna redukcji ręcznej {#manual-checklist}

1. Dodaj archiwum, ustaw tryb i kalibrację, następnie kliknij **Start reduction**.
2. Porównaj wybrane BBC z konfiguracją obserwacji. Użyj BBC 3 dla LHC i BBC 4 dla RHC, jeśli te pozycje odpowiadają pomiarowi.
3. Dla każdej polaryzacji przejrzyj skany, dopasuj linię bazową poza liniami, popraw tylko uzasadnione wąskie zakłócenia i zaakceptuj poprawne reszty do uśrednienia.
4. Użyj **Finish LHC** lub **Finish RHC**, obejrzyj i w razie potrzeby popraw średnią. Sprawdź kalibrację.
5. Potwierdź LHC przez **Finish polarization**. W razie potrzeby wybierz ścieżkę wyjściową i potwierdź RHC przez **Finish reduction**.
6. Sprawdź ścieżkę FITS, jednostki, ostrzeżenia o siatkach oraz profile I i V.

## Lista kontrolna redukcji automatycznej {#automatic-checklist}

1. Sprawdź tryb każdego archiwum w kolejce. Grupuj obserwacje według wymaganych numerów BBC.
2. Wybierz **Auto reduce selected** lub **Auto reduce all**. Sprawdź numery BBC, kalibrację, zgodę na nadpisanie i katalog wyjściowy.
3. Uruchom partię i sprawdź każdy wiersz pod kątem błędów lub ostrzeżeń.
4. Użyj **Review reduction** dla każdego wyniku. Zweryfikuj propozycje modelu, skany, dopasowania, naprawy RFI, jednostki i widma.
5. Popraw wynik w **Edit LHC** lub **Edit RHC**, potwierdź każdą zmienioną polaryzację przyciskiem **Finish revision** i sprawdź zapisany plik.

## Skróty klawiaturowe {#shortcuts}

Podstawowe skróty są dostępne w **Help → Keyboard shortcuts…**. Tabela podaje zapis Ctrl dla Linuksa i Windows. Standardowy skrót otwierania pliku w macOS to zwykle **⌘O**.

| Skrót | Widok | Działanie |
| --- | --- | --- |
| **Ctrl+O** | Główne okno | **Add observation archives…** |
| **Ctrl+Shift+W** | Redukcja, podsumowanie lub przegląd | **Back to workspace** |
| **Enter** | Aktywna tabela obszaru roboczego | Rozpocznij, wznów lub przejrzyj wybrany wiersz |
| **← / →** | Wybór lub przegląd skanów | Poprzedni lub następny skan, z przejściem między końcami listy |
| **K** | Wybór lub przegląd skanów | **Add to stack** |
| **D** | Wybór lub przegląd skanów | **Discard from stack** |
| **F** | Skan lub podsumowanie polaryzacji | **Fit polynomial mode** lub **Fit Polynomial** |
| **R** | Skan lub podsumowanie polaryzacji | **Remove channels** |
| **I** | Wybór skanów | **Automatic mode** do wyboru według progu |
| **I** | Podsumowanie polaryzacji | **Zoom** |
| **A** | **Automatic mode** po ustawieniu progu | **Process scans** |
| **1–9**, **T** | Skan lub podsumowanie polaryzacji | Ponowne dopasowanie stopnia 1–9 lub 10 |
| **B** | Podsumowanie polaryzacji | **Set default range** |
| **N** | Podsumowanie polaryzacji | Zakończ polaryzację, redukcję lub poprawkę, albo ponów zapis |
| **P** | Widok końcowy lub widok poprawki | **Back to workspace** |
| **Esc** | Okno **Calibration coverage** | **Skip calibration download** |

## Słownik {#glossary}

| Termin | Znaczenie |
| --- | --- |
| **Temperatura antenowa** | Sygnał w skali temperatury, w kelwinach (K). Pomnożenie przez współczynnik w Jy/K daje gęstość strumienia. |
| **Linia bazowa i przedziały kontinuum** | Gładki składnik modelowany wielomianem oraz przedziały widma bez linii, które wyznaczają dopasowanie. |
| **BBC** | Tor przemiany do pasma podstawowego (ang. baseband converter). Wybór numeru wskazuje strumień widmowy z własną siatką kanałów, częstotliwości i prędkości. |
| **Kanał i siatka widmowa** | Pojedyncza próbka widma i uporządkowany zestaw współrzędnych próbek. Wybrany przedział obejmuje kanały według położenia ich środków. |
| **FITS** | Flexible Image Transport System. SSDDR zapisuje obie zredukowane polaryzacje z metadanymi w jednym pliku FITS. |
| **Gęstość strumienia i Jy** | Strumień na jednostkę szerokości pasma. Jeden jansky to 10⁻²⁶ W m⁻² Hz⁻¹. |
| **Frequency-switch i składanie** | Naprzemienne ustawienia częstotliwości odbiornika i złożenie dwóch połówek reszty za pomocą połowy ich różnicy w kolejności stosowanej przez SSDDR. |
| **IERS B i DE430** | Dane odniesienia orientacji Ziemi i efemeryda Układu Słonecznego JPL, używane do poprawek astronomicznych. |
| **LHC i RHC** | Lewa i prawa polaryzacja kołowa. SSDDR redukuje każdą niezależnie przed połączeniem. |
| **MJD** | Zmodyfikowana data juliańska, czyli data juliańska pomniejszona o 2400000,5. Określa epokę obserwacji, zakres kalibracji i część nazwy pliku. |
| **On-off** | Pary pomiarów źródła i pozycji odniesienia. SSDDR zachowuje resztę po odjęciu linii bazowej bez składania. |
| **Prędkość radiowa LSR** | Prędkość Dopplera w konwencji radiowej i względem lokalnego standardu spoczynku, na wykresie w km/s. |
| **Reszta i średnia (stack)** | Widmo po odjęciu linii bazowej i średnia o równych wagach z zaakceptowanych reszt danej polaryzacji. |
| **Częstotliwość spoczynkowa** | Laboratoryjna częstotliwość przejścia używana do interpretacji osi prędkości. |
| **RFI** | Zakłócenia radiowe. Wąskie zakłócenia można interpolować, a silne lub pokrywające się z linią mogą wymagać odrzucenia skanu. |
| **RMS i SNR** | Pierwiastek średniej kwadratowej rozrzutu i stosunek sygnału do szumu. Pomagają ocenić jakość skanu. |
| **Stokes I i V** | W SSDDR I to średnia LHC i RHC, a V to RHC minus LHC. |
| **Tsys** | Temperatura systemowa, wskazująca na szum odbiornika i otoczenia. |
