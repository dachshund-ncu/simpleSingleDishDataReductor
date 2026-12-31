# Kalibracja widm {#calibration}

## Kalibracja z tablic podczas redukcji ręcznej {#table-calibration}

Obserwacje w paśmie X (w tym metanol 12,2 GHz) domyślnie pozostają w K również przy włączonej automatycznej kalibracji. Aby zapisać wynik w Jy, podaj własny współczynnik Jy/K dla każdej polaryzacji. Usuń jawne żądania kalibracji z tablicy z zapisanych zadań. SSDDR pomija `CALTAB_X` w starszych konfiguracjach, przy imporcie lokalnym i w pamięci podręcznej. Możesz zachować te pliki. Odświeżanie nadal aktualizuje `CALTAB_M`. Istniejące pliki FITS zachowują oryginalne jednostki i metadane kalibracji.

Nierozpoczęte archiwa dziedziczą początkowo ustawienie kalibracji z obszaru roboczego. **Disable automatic calibration** zmienia wartość domyślną dla tych wpisów. Zaznaczenie pola w kolumnie **Auto calibration** włącza automatyczną kalibrację dla danego archiwum. **Use workspace calibration default** przywraca dziedziczenie ustawienia. Wartość zostaje ustalona przy rozpoczęciu redukcji. Opcja `--nocal` zmienia wartość początkową tylko w bieżącym uruchomieniu.

Podczas otwierania lub ponownego odczytu archiwum SSDDR sprawdza dostępność tablic i zakres dat osobno dla każdego wybranego BBC w obsługiwanym zakresie częstotliwości. Pozostałe BBC nie wywołują monitu o pobranie tablic i pozostają w K, dopóki nie podasz ręcznie współczynnika Jy/K. W oknie **Calibration coverage** wybierz **Download caltabs**, aby spróbować odświeżyć tablice, lub **Skip calibration download**, aby kontynuować z dostępnymi danymi. **Esc** wybiera pominięcie pobierania. Przy otwieraniu podsumowania polaryzacji współczynnik z tablicy jest stosowany według następujących reguł.

- W zakresie dat MJD objętym tablicą SSDDR interpoluje współczynnik w Jy/K.
- Dla skończonej daty MJD poza zakresem redukcja ręczna używa najbliższego skrajnego wpisu. Ostrzeżenie wskazuje epokę tego wpisu. Porównaj ją z datą obserwacji przed użyciem skalibrowanego strumienia.
- Brak tablic, niepoprawna data lub brak jednoznacznego przypisania częstotliwości BBC do pasma tablicy uniemożliwia automatyczną kalibrację.

Sprawdź wykres kalibracji, pasek stanu i ostrzeżenia podsumowania. Zweryfikuj współczynniki i jednostki obu polaryzacji. Gdy używasz skrajnego wpisu, zanotuj w dokumentacji redukcji zarówno datę obserwacji, jak i epokę kalibracji.

![Okno Calibration coverage dla obu BBC przy braku lokalnych tablic](../../screenshots/calibration-coverage.png)

## Pobieranie i import tablic {#calibration-tables}

- **Advanced → Download caltabs** odświeża tablice z dostępnych źródeł. Rozpoczęta obserwacja może otrzymać nowe dostępne współczynniki. W jej podsumowaniu użyj **Use calibrations**, aby zastosować współczynnik z tablicy. Samo odświeżenie zachowuje wcześniej zastosowany współczynnik i dane o jego pochodzeniu.
- Aby zaimportować tablice offline, wybierz **Advanced → Load caltabs manually…**. Wskaż katalog zawierający `CALTAB_M`, albo bezpośrednio katalog pasma. Każde importowane pasmo wymaga obu plików `CALTAB_L1` i `CALTAB_R1`. Każdy wiersz danych zaczyna się od MJD pomniejszonej o 50000, a następnie zawiera współczynnik w Jy/K. Przejrzyj zakres dat dla obu polaryzacji i potwierdź import. Pozostałe poprawne tablice zostaną zachowane.

## Współczynnik ręczny i praca w kelwinach {#manual-calibration}

W podsumowaniu **Set cal coeff manually** otwiera okno **Manual calibration**. Wprowadź dodatnią wartość w **Coefficient (Jy/K)** na podstawie danych kalibracyjnych i kliknij **Set**. W razie potrzeby powtórz czynność dla drugiej polaryzacji z jej własnym współczynnikiem. Zanotuj pochodzenie każdej wartości. SSDDR skaluje widmo wyjściowe z nieskalibrowanych próbek, więc zmiana współczynnika zastępuje wcześniejsze skalowanie.

**Cancel calibrations** przywraca temperaturę antenową (K). Gdy automatyczna kalibracja jest wyłączona, SSDDR pomija automatyczny odczyt tablic, pytanie o zakres dat i zastosowanie współczynnika. Nadal możesz wprowadzić współczynnik ręcznie. Widmo ze współczynnikiem 1 jest skalibrowane i ma jednostkę Jy. Przed zapisem FITS obie polaryzacje muszą mieć tę samą jednostkę, K albo Jy.

![Wprowadzenie ręcznego współczynnika kalibracji w Jy/K](../../screenshots/manual-calibration.png)
