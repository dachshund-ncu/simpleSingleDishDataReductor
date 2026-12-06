# Praca z archiwami obserwacji {#workspace}

1. Kliknij **Add observation archives…** lub wybierz **File → Add observation archives…**. Wskaż oryginalne archiwa `.tar.bz2`. Obszar roboczy dodaje po jednym wierszu na archiwum. Ponowne dodanie tego samego archiwum, również przez dowiązanie symboliczne, zachowuje istniejący wpis.
2. Zaznacz wiersz i sprawdź **Observing mode** oraz kolumnę **Auto calibration**. Domyślnie wybrany jest tryb **Frequency-switch**. Dla par źródło–pozycja odniesienia wybierz **On-off**. Pole kalibracji dotyczy danego archiwum.
3. Kliknij **Start reduction**, kliknij dwukrotnie wiersz lub naciśnij **Enter**, kiedy aktywna jest tabela. Podczas odczytu pojawia się nazwa archiwum i wskaźnik ładowania. W razie błędu wiersz pozostaje dostępny do ponownej próby.
4. Użyj **Back to workspace**, aby przełączyć obserwację. Zaznacz wiersz i kliknij **Resume reduction**, aby wrócić do poprzedniego etapu, numeru skanu, zakresów wykresów i zaznaczonych granic. Dla zakończonych obserwacji, których sesje są nadal otwarte, kliknij **Review reduction**.

![Archiwum Cep A w trybie Frequency-switch oczekuje na redukcję](../../screenshots/workspace-observations.png)

| Stan | Znaczenie |
| --- | --- |
| **Not started** (pomarańczowy) | Archiwum oczekuje w kolejce. Możesz ustawić tryb obserwacji i kalibrację. Po nieudanym odczycie lub próbie automatycznej wpis może pozostać dostępny do ponowienia. |
| **In progress** (niebieski) | Trwa redukcja lub wprowadzono zmiany w gotowym wyniku. **Resume reduction** przywraca zachowaną pracę. |
| **Completed** (zielony) | Zapisano produkt FITS. **Review reduction** otwiera widok obu polaryzacji. |
| **Completed with warning** (czerwony) | Zapisano FITS z ostrzeżeniem, np. o różnicy współrzędnych siatek lub użyciu skrajnego wpisu z tablicy kalibracji. Zaznacz wiersz, aby odczytać szczegóły. |

Kliknij wiersz prawym przyciskiem, aby znaleźć akcję rozpoczęcia, wznowienia lub przeglądu, **Reset reduction** albo **Remove from workspace**. Reset po potwierdzeniu usuwa zachowaną sesję wraz z edycjami, odblokowuje ustawienia i przywraca stan **Not started**. Opublikowane pliki pozostają na dysku jako wcześniejsze eksporty. Usunięcie rozpoczętego wpisu także wymaga potwierdzenia i zachowuje wyeksportowane pliki. Jeśli brakuje pliku wejściowego, program może udostępnić **Relocate missing archive…**.

W otwartej redukcji ręcznej **File → Reload archive** ponownie odczytuje archiwum po potwierdzeniu. **Advanced → On-off data reduction** po potwierdzeniu inicjuje aktywną redukcję ponownie w drugim trybie. W obszarze roboczym ustawia tryb domyślny dla nowych archiwów. Aby przejść do innej już otwartej obserwacji, użyj **Back to workspace**.

Jeśli SSDDR uruchomi się bez archiwów, a historia zawiera wpisy, okno **Recent workspaces** udostępnia **Resume selected workspace**, **New empty workspace** i **Remove from history**. Przywracane są metadane wpisów i ścieżki zakończonych produktów FITS, których pliki można zweryfikować. Otwórz te pliki w [RT4SV++](#rt4sv), aby obejrzeć zapisane widma. Decyzje o skanach, edycje i szczegóły propozycji modelu pozostają w pamięci, dopóki program jest otwarty. Przy zamykaniu z niezakończonymi redukcjami pojawia się prośba o potwierdzenie.
