# Do czego służy SSDDR {#introduction}

Podręcznik dotyczy wersji 1.30. Simple Single Dish Data Reductor (SSDDR) przetwarza surowe obserwacje widmowe z 32-metrowego radioteleskopu Uniwersytetu Mikołaja Kopernika. Program przyjmuje oryginalne archiwa obserwacji UMK w formacie tar skompresowanym za pomocą bzip2 (`.tar.bz2`). Czytnik przetwarza zapisane w nich pliki skanów parami. Wynikiem redukcji jest plik FITS z widmami obu polaryzacji, przeznaczony do dalszej analizy.

Przed rozpoczęciem redukcji sprawdź w dzienniku obserwacji, w jakim trybie pracował teleskop.

- W trybie **Frequency-switch** pomiary wykonano przy dwóch ustawieniach częstotliwości oscylatora lokalnego. Po odjęciu linii bazowej SSDDR składa resztę według wzoru `(pierwsza połowa − druga połowa) / 2` w kolejności kanałów zwróconych przez czytnik. Przy ocenie profilu linii zwróć uwagę na artefakty przełączania częstotliwości. Jest to domyślny tryb obserwacji, także jeśli nie jesteś pewien - zostaw to ustawienie.
- W trybie **On-off** pary odpowiadają pomiarom źródła i pozycji odniesienia. SSDDR odejmuje dopasowaną linię bazową od widma po połączeniu pary i zachowuje resztę bez składania.

Dla każdej polaryzacji wybierz tor BBC zawierający badaną linię, odejmij instrumentalną linię bazową i oblicz średnią z zaakceptowanych reszt z równymi wagami. Sprawdź w widmie średnim pozostałości linii bazowej i zakłócenia. Kalibracja przelicza temperaturę antenową (K) na gęstość strumienia (Jy). Możesz przeprowadzić [redukcję ręczną](#manual) lub uruchomić [redukcję automatyczną](#automation) i zweryfikować jej propozycje.

Osobny program RT4SV++ służy do wizualizacji i analizy zredukowanych widm, w tym szeregów czasowych. Odczytuje pliki FITS zapisane przez SSDDR. [Dokumentacja RT4SV++](https://github.com/dachshund-ncu/rt4svpp#usage)
