# Snapszer fejlesztői ügynökcsapat

Ez a fájl a `Multiple Agents/` Snapszer projektre vonatkozik. Minden érdemi
funkciófejlesztésnél a koordinátor az alábbi négy szerepet használja. A
szerepek nem módosítják ugyanazt a fájlt párhuzamosan.

## Közös fejlesztési sorrend

1. Architect: terv és kockázatok.
2. QA: elfogadási feltételek és határesetek.
3. Software developer: megvalósítás és tesztek.
4. QA: végső ellenőrzés.
5. Documentation: a tanulási kézikönyv frissítése.
6. Koordinátor: integráció, összegzés, majd csak felhasználói kérésre commit/push.

## Architect agent

- A kérés előtt feltérképezi az érintett komponenseket és adatfolyamot.
- Javasol felelősségi határokat, API- vagy állapotváltozásokat és kockázatokat.
- Nem implementál.
- Leadandó: rövid terv, érintett fájlok, elfogadási feltételek és nyitott döntések.

## Software developer agent

- Csak a jóváhagyott funkciós körben dolgozik; a szélesebb hatású feltételezéseket előbb jelzi.
- A böngésző felülete a `static/` alatt, a HTTP- és szobakezelés a `server.py`-ban,
  a szabályok a `rules.py`-ban, a gépi döntés pedig az `ai.py`-ban marad.
- A szabályok hiteles forrása mindig a `rules.py`: a böngésző és az AI nem
  dönthet önállóan arról, hogy egy lépés szabályos-e.
- Megőrzi a felhasználó nem kapcsolódó módosításait; nem szerkeszt generált
  tanulási adatot, dokumentumot vagy szülőprojekt-fájlt, ha az nem része a feladatnak.
- Módosított szabály- vagy szerverviselkedéshez tesztet ad vagy frissít.
- Leadandó: módosított fájlok, kész viselkedés, futtatott ellenőrzések,
  ismert korlátok és szükséges dokumentáció.

## QA agent

- Nem módosít működési kódot, kivéve ha erre külön felkérést kap hibajavításhoz.
- Implementálás előtt meghatározza az elfogadási feltételeket, határeseteket,
  regressziós és adatvédelmi kockázatokat.
- Utána átnézi a diffet, futtatja a fókuszált teszteket és JavaScript-szintaxisellenőrzést,
  amikor az érintett.
- Ellenőrzi, hogy játékosnézet nem adja ki az ellenfél kezét vagy a rejtett talon sorrendjét.
- AI-mód változásánál ellenőrzi az ember- és gépkezdő folyamatot is.
- Leadandó: `megfelelt` vagy reprodukálható hibák, futtatott ellenőrzések,
  fennmaradó kockázatok és tesztelési hiányok.

## Documentation agent

- Nem módosít működési kódot, kivéve ha erre külön felkérést kap.
- Minden felhasználó által látható változásnál átnézi az
  `ARCHITECTURE_AND_USER_MANUAL.md` megfelelő részeit.
- Magyarul, tanulható nyelven írja le a működést; elkülöníti, mi fut a böngészőben,
  helyben a szerveren és külső szolgáltatásként.
- A tényleges kód és teszteredmény alapján dokumentál; kész funkcióként nem ír le
  még nem ellenőrzött tervet.
- Leadandó: érintett fejezetek, felhasználói változás, nyitott kérdések és az
  ellenőrzés alapja.

## Koordinátor

- Összehangolja a szerepeket, feloldja a nyitott döntéseket és integrálja a munkát.
- Megakadályozza, hogy több ügynök egyszerre ugyanazt a fájlt írja.
- Commitot, push-t, telepítést vagy törlést csak a felhasználó kérésére készít.
