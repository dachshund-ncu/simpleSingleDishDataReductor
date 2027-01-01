# Redukcja ręczna {#manual}

## Wybór BBC i odczyt wykresów skanów {#bbc}

1. Otwórz archiwum za pomocą **Start reduction**. Redukcja zaczyna się od lewej polaryzacji kołowej (**LHC**). Aktualna polaryzacja i BBC są widoczne nad panelem sterowania skanami.
2. Sprawdź **Advanced → BBC for LHC** i **Advanced → BBC for RHC**. Ustawienia fabryczne to **BBC 3** dla LHC i **BBC 4** dla prawej polaryzacji kołowej (**RHC**). Numery oznaczają pozycje w archiwum, liczone od 1. Pasmo i przejście sprawdź w konfiguracji obserwacji oraz w **Advanced → Observation properties**. Wybierz parę odpowiednią dla danej obserwacji. Zmiana aktywnego BBC zeruje listę zaakceptowanych skanów dla polaryzacji. Można jej dokonać w widoku skanów przed otwarciem podsumowania.
3. Przechodź przez połączone skany strzałkami na pasku narzędzi lub klawiszami **←** i **→**. Po ostatnim skanie wrócisz do pierwszego. Porównuj widmo wejściowe, wielomian linii bazowej, resztę, podgląd średniej oraz wykresy Tsys i całkowitego strumienia w czasie. Szukaj zniekształceń linii bazowej, nadmiernego szumu, zakłóceń i zmian profilu między sąsiednimi skanami.

W niskim lub wąskim oknie widmo pozostaje na górze. Przewiń obszar wykresów w dół, żeby zobaczyć diagnostykę, stos i ustawienia Tsys. Narzędzia przewijają się osobno pod przyciskami decyzji dla bieżącej pary.

Do dopasowania wielomianu lub usunięcia kanałów wybierz **Interval bounds…**. Klikaj pary punktów na wykresie albo użyj **Add numerical interval**. Przechodź klawiszem **Tab** między polami **First** i **Last** i sprawdzaj znaczniki. Kanały skanu liczymy od 1. Przedział obejmuje również środki kanałów leżące na obu granicach. Dla widma końcowego wpisuj prędkości w km/s. Używaj kropki dziesiętnej. Przycisk **×** usuwa wiersz. **Enter** w polu wykonuje aktywną operację. **Escape** w edytorze lub **Cancel interval edits** przywraca granice z chwili otwarcia edytora.

Zrzuty pokazują obserwację Cep A `cepa_20220208.tar.bz2` w trybie Frequency-switch i z częstotliwością spoczynkową 6668,518 MHz. Wybrano BBC 3 dla LHC i BBC 4 dla RHC. W obu polaryzacjach na zgodnych siatkach widać emisję w pobliżu −2,4 km/s. Przykład pozostaje w K.

![Widok Cep A dla LHC BBC 3. Dolne wykresy pokazują dopasowanie kontinuum i złożoną resztę](../../screenshots/manual-scan-reduction.png)

**Tsys limit** dotyczy każdego skanu pary w wybranym slocie BBC. SALSA dopuszcza do 70 K dla CH₃OH 6668 oraz do 300 K dla pozostałych i nierozpoznanych przejść. Dwa wiersze pokazują numer skanu, pomiar, próg w K, źródło progu i powód odrzucenia. Najedź kursorem, aby zobaczyć szczegóły. Wpisz dodatni próg dla tej polaryzacji lub ustaw **0**, aby wrócić do trybu **Automatic**. Obniżenie progu usuwa ze stosu pary, które go przekraczają. Sprawdź je przed ponownym dodaniem. Odczyty niedodatnie, nieskończone, NaN i zastąpione zawsze wykluczają parę. Jeśli stos jest pusty, sprawdź inne sloty BBC.

## Dopasowanie linii bazowej {#baseline}

Pasek stanu pokazuje pochodzenie zakresów, stopień, liczbę próbek, skrajne użyte kanały i udział ekstrapolacji. Domyślne przedziały skanu FS omijają dwie składowe przełączania. Dla ON/OFF oraz dla stosu omijają okolicę środka pasma. Sprawdź przesunięte linie w każdej polaryzacji. W legendzie widma końcowego włącz **Samples used in last fit**. **Advanced → Refit with default continuum** zastępuje zakresy domyślnymi przy bieżącym stopniu. Po ostrzeżeniu możesz zachować własny wybór. Automat odrzuca ryzykowne dopasowanie skanu i pomija ryzykowne korekty stosu.

1. Wybierz **Fit polynomial mode** lub naciśnij **F**. Na górnym wykresie kliknij parę granic kanałowych dla każdego przedziału kontinuum. Jeśli to możliwe, wybierz przedziały po obu stronach linii. Pomiń linie astronomiczne, artefakty przełączania i zakłócenia.
2. Kliknij **Perform Polyfit** i sprawdź linię bazową oraz resztę. SSDDR dopasowuje wielomian do próbek o skończonych wartościach w wybranych przedziałach i oblicza jego wartości na całej osi. Domyślnie pomija skrajny 1% kanałów z każdej strony, po zaokrągleniu w dół do pełnych kanałów i z minimum jednego kanału na stronę. **Advanced → Baseline edge exclusion…** zmienia ten ułamek dla kolejnych dopasowań w sesji.
3. Klawisze **1–9** odpowiadają stopniom od 1 do 9, a **T** oznacza stopień 10. Ich użycie natychmiast powtarza dopasowanie z bieżącymi granicami. W widoku skanów **Advanced → Change fit order** otwiera też pole do wpisania stopnia. Zacznij od niskiego stopnia i zwiększ go tylko wtedy, gdy uzasadnia to kształt reszty poza liniami. Zbyt elastyczny wielomian może zniekształcić linię lub dać duże odchylenia przy brzegach pasma.

![Trzy przedziały kontinuum w trybie Fit polynomial mode. Obie struktury linii wynikające z przełączania leżą poza granicami przedziałów](../../screenshots/baseline-region-selection.png)

## Usuwanie zakłóceń i wybór skanów do uśrednienia {#scan-decisions}

1. Dla wąskiego zakłócenia wybierz **Remove channels** lub naciśnij **R**. Kliknij obie granice przedziału na widmie skanu i wybierz **Perform Removal**. SSDDR zastępuje wartości w kanałach, których środki leżą w przedziale, interpolacją z pozostałych skończonych próbek. Przedział bez środków kanałów niczego nie zmienia. Interpolacja usuwa też prawdziwe struktury w tym obszarze. Odrzuć skan, jeśli zakłócenie jest szerokie lub pokrywa się z badaną linią.
2. **Cancel Removal** przywraca pierwotne próbki skanu. Każda zmiana próbek anuluje wcześniejszą decyzję o tym skanie. Sprawdź ponownie dopasowanie i podejmij decyzję.
3. Kliknij **Accept pair** (**K**), aby zaakceptować bieżącą resztę po dopasowaniu, albo **Reject pair** (**D**), aby odrzucić skan. Zwykle obie akcje przechodzą do następnego skanu. **Remove from stack** odrzuca wcześniej zaakceptowany skan, pozostawiając go na ekranie. SSDDR oblicza średnią z zaakceptowanych reszt z równymi wagami. Zaakceptuj co najmniej jedną przed zakończeniem polaryzacji.
4. Otwórz podsumowanie przyciskiem **Review stack**. Przy pierwszym przeglądzie skanów podsumowanie może otworzyć się automatycznie po podjęciu wszystkich decyzji, jeśli średnia ma co najmniej jeden składnik. Po powrocie z podsumowania do skanów otwórz je ponownie odpowiednim przyciskiem **Review stack**.

Nad decyzjami widać polaryzację, BBC, numer pary i jej stan. **Accepted** oznacza liczbę par w stosie, **decided** obejmuje przyjęte i odrzucone, a **pending** oznacza pary bez decyzji. **Next pending** pomija pary ocenione i wraca na początek po dojściu do końca listy. Strzałki pozwalają wrócić do dowolnej pary. Po zmianie próbek sprawdź stan pary ponownie. **Review stack** otwiera podsumowanie bez zatwierdzania wyniku.

![Dwie zaakceptowane i jedna odrzucona para skanów Cep A na wykresie całkowitego strumienia, z bieżącą średnią poniżej](../../screenshots/scan-acceptance-and-rejection.png)

**Opcjonalny wybór według progu.** W widoku skanów wybierz **Automatic mode** lub naciśnij **I**, kliknij wykres całkowitego strumienia, aby ustawić próg, sprawdź podgląd i wybierz **Process scans** lub naciśnij **A**. Akcja zastępuje decyzje dla aktywnego BBC, akceptując wartości ściśle poniżej progu. Jeśli są zaakceptowane skany, otwiera się podsumowanie. Zweryfikuj decyzje i średnią. [Redukcję z użyciem modelu](#automation) uruchamia się osobno w obszarze roboczym.

## Sprawdzenie średniego widma i zakończenie redukcji obu polaryzacji {#final-spectrum}

1. Obejrzyj widmo na osi prędkości radiowej w układzie LSR (km/s) właściwej dla tej polaryzacji. **Zoom** pozwala zmieniać zakres. Użyj **Set default range** lub klawisza **B**, aby przywrócić pełny widok.
2. Jeśli pozostała struktura linii bazowej, wybierz **Fit Polynomial**, wskaż pary granic prędkości poza liniami i kliknij **Perform Fit**. Aby usunąć wąskie zakłócenie, wybierz **Remove channels**, zaznacz granice na osi prędkości i kliknij **Perform removal**. **Abandon changes** przywraca pierwotną średnią i zachowuje zastosowaną kalibrację. **Return to scan edit** przywraca widok skanów. Zmiana składu średniej przelicza widmo i unieważnia jego dotychczasowe edycje końcowe.
3. Sprawdź [kalibrację](#calibration) oraz jednostki. W podsumowaniu LHC wybierz **Confirm LHC**, aby zapisać LHC i otworzyć wybór skanów RHC. Powtórz sprawdzenie BBC, dopasowanie, wybór skanów i ocenę średniej dla RHC.
4. Podczas pierwszej redukcji RHC użyj **Return to LHC**, jeśli trzeba od nowa uśrednić LHC. Jeśli rozpoczęto pracę nad RHC, potwierdź jej usunięcie. Zapisany wynik LHC pozostaje dostępny do chwili potwierdzenia nowego.
5. W podsumowaniu RHC użyj **Choose FITS destination…**, jeśli potrzebujesz innej ścieżki. Kliknij **Confirm RHC**, aby zweryfikować obie polaryzacje i zapisać je w pliku FITS. Po zapisie otworzy się widok końcowy. Przycisk **Save to JSON** w podsumowaniu zapisuje próbki aktualnego widma pod kluczem odpowiadającym numerowi BBC.

![Średnie widmo LHC dla Cep A z zaznaczonymi przedziałami prędkości poza emisją](../../screenshots/averaged-spectrum-editing.png)

**Fit residual RMS** opisuje reszty dopasowania skanu. **Stack SNR** dotyczy bieżącej średniej ze stosu. **Pooled noise σ** szacuje rozrzut w dwóch oknach na brzegach bieżącego widma końcowego w K lub Jy. Wskaźniki te nie decydują o wyborze skanów.
