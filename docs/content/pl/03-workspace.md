# Praca z archiwami obserwacji {#workspace}

1. Kliknij **Add observation archives…** lub wybierz **File → Add observation archives…**. Wskaż oryginalne archiwa `.tar.bz2`. Obszar roboczy dodaje po jednym wierszu na archiwum. Ponowne dodanie tego samego archiwum, również przez dowiązanie symboliczne, zachowuje istniejący wpis.
2. Zaznacz wiersz i sprawdź **Observing mode** oraz **Auto calibration**. Pozostaw **Use job default (Auto)**, aby domyślnie rozpoznawać tryb każdego pliku osobno. Wybór **Auto**, **FS** lub **ON/OFF** w wierszu ma pierwszeństwo przed ustawieniem zadania.
3. Kliknij **Start reduction**, kliknij dwukrotnie wiersz lub naciśnij **Enter**, kiedy aktywna jest tabela. Podczas odczytu pojawia się nazwa archiwum i wskaźnik ładowania. W razie błędu wiersz pozostaje dostępny do ponownej próby.
4. Użyj **Back to workspace**, aby przełączyć obserwację. Zaznacz wiersz i kliknij **Resume reduction**, aby wrócić do bieżącego etapu. Podczas oceny par SSDDR pozostawia parę bez decyzji lub szuka następnej takiej pary. Przy zaznaczaniu zakresu i poprawianiu gotowego wyniku zachowuje bieżącą parę. Dla zakończonych obserwacji, których sesje są nadal otwarte, kliknij **Review reduction**.

![Archiwum Cep A w trybie Frequency-switch oczekuje na redukcję](../../screenshots/workspace-observations.png)

| Stan | Znaczenie |
| --- | --- |
| **Not started** (pomarańczowy) | Archiwum oczekuje w kolejce. Możesz ustawić tryb obserwacji i kalibrację. Po nieudanym odczycie lub próbie automatycznej wpis może pozostać dostępny do ponowienia. |
| **In progress** (niebieski) | Trwa redukcja lub wprowadzono zmiany w gotowym wyniku. **Resume reduction** przywraca zachowaną pracę. |
| **Completed** (zielony) | Zapisano produkt FITS. **Review reduction** otwiera widok obu polaryzacji. |
| **Completed with warning** (czerwony) | Zapisano FITS z ostrzeżeniem, np. o różnicy współrzędnych siatek lub użyciu skrajnego wpisu z tablicy kalibracji. Zaznacz wiersz, aby odczytać szczegóły. |

Kliknij wiersz prawym przyciskiem, aby znaleźć akcję rozpoczęcia, wznowienia lub przeglądu, **Reset reduction** albo **Remove from workspace**. Reset po potwierdzeniu usuwa zachowaną sesję wraz z edycjami, odblokowuje ustawienia i przywraca stan **Not started**. Opublikowane pliki pozostają na dysku jako wcześniejsze eksporty. Usunięcie rozpoczętego wpisu także wymaga potwierdzenia i zachowuje wyeksportowane pliki. Jeśli brakuje pliku wejściowego, program może udostępnić **Relocate missing archive…**.

W **Advanced → Observing mode** możesz wymusić FS lub ON/OFF i wrócić do Auto. Z poziomu obszaru roboczego ustawiasz w ten sposób tryb nowych archiwów. **File → Reload archive** ponownie odczytuje RAW po potwierdzeniu.

SALSA sprawdza oryginalne pary przed dopasowaniem i składaniem. Etykieta pokazuje tryb redukcji i źródło decyzji. Najedź na nią, aby sprawdzić żądanie, sugestię, uzasadnienie i diagnostykę BBC. **FS · Auto fallback** oznacza, że detekcja była nierozstrzygnięta, np. z powodu zbyt małej liczby użytecznych par. Sprawdź dziennik obserwacji. **Detector conflict** ostrzega, że ręczny wybór jest sprzeczny z sugestią. Tryb zastępczy ani ręczny nie potwierdzają sposobu akwizycji. Nadal obowiązują limity Tsys.

Zmiana samego źródła decyzji zachowuje poprawki. Przy zmianie geometrii SSDDR pyta przed odrzuceniem pracy. Anuluj, aby ją zachować, lub zacznij od nowych siatek, zakresów dopasowania i pustych stosów. Sprawdź ponownie obie polaryzacje oraz kalibrację. Zapisane pliki pozostają na dysku. Historia zachowuje wybór i szczegóły decyzji. Starsze nierozpoczęte wpisy z domyślnym FS przechodzą na Auto. Wcześniejsze produkty zachowują pierwotną interpretację.

Jeśli SSDDR uruchomi się bez archiwów, a historia zawiera wpisy, okno **Recent workspaces** udostępnia **Resume selected workspace**, **New empty workspace** i **Remove from history**. Przywracane są metadane wpisów i ścieżki zakończonych produktów FITS, których pliki można zweryfikować. Otwórz te pliki w [RT4SV++](#rt4sv), aby obejrzeć zapisane widma. Decyzje o skanach, edycje i szczegóły propozycji modelu pozostają w pamięci, dopóki program jest otwarty. Przy zamykaniu z niezakończonymi redukcjami pojawia się prośba o potwierdzenie.
