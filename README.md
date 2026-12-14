# pelikalenterisisu

Siuntion Sisun pelikalenteri valmennukselle: kaikkien ryhmien pelit myClubista.

Kaikkien Sisun ryhmien pelit yhdellä tiiviillä sivulla. Korvaa valmentajien
"Pelikalenteri Sisu" -Sheetsin.

- Jokaisella ryhmällä oma väri. Päivän otsikkorivillä näkyvät kaikki ryhmät,
  joilla on sinä päivänä pelejä.
- Suodatus ryhmän (yksi tai useampi), tapahtumatyypin, paikan ja päivämäärien
  mukaan, lisäksi "vain viikonloput" ja "näytä menneet".
- Suodattimet tallentuvat sivun osoitteeseen, joten oman näkymän voi
  lisätä kirjanmerkiksi tai jakaa linkkinä.
- Kellonajoista näkyy ensimmäisen pelin alku (lihavoituna) ja paikallaoloaika.
- Futsal-pelit näkyvät ryhmällä 2016 valkoinen.
- Sivu päivittyy automaattisesti kerran tunnissa klo 6–22 (kesäaikana klo 7–23).
- "Päivitä nyt" -painike avaa GitHubin, jossa päivityksen voi käynnistää heti
  (Run workflow). Se vaatii GitHub-tunnuksen ja oikeudet repoon.
  Tapahtumat muokataan aina myClubissa, ei tällä sivulla.

## Miten se toimii

1. GitHub Actions (`.github/workflows/pages.yml`) ajaa `build.py`:n.
2. `build.py` hakee myClubin pelikalenterin `.ics`-syötteen, poistaa
   sähköpostit, puhelinnumerot, myClub-linkit ja osallistujarivit, ja
   kirjoittaa sivun `site/index.html` pohjasta `template.html`.
3. Sivu julkaistaan GitHub Pagesiin.

Vain Pythonin standardikirjasto, ei riippuvuuksia.

## Käyttöönotto (kerran)

1. **Settings → Secrets and variables → Actions → New repository secret**:
   nimi `MYCLUB_ICS_URL`, arvoksi myClubin pelikalenterin `.ics`-linkki.
   Linkkiä ei koskaan kirjoiteta repoon, koska repo on julkinen.
2. **Settings → Pages → Build and deployment → Source: GitHub Actions**.
3. **Actions → Päivitä pelikalenteri → Run workflow**.

## Ryhmät ja värit

`ryhmat.json` kertoo ryhmien nimet, värit ja tunnisteet (muut kirjoitusasut,
joilla ryhmä voi näkyä tapahtuman nimessä). Ryhmä tunnistetaan tässä
järjestyksessä: tapahtuman kuvauksen rivi `Ryhmä: ...`, sitten tapahtuman
nimi. Uusi ryhmä, jota ei ole listassa, saa värin automaattisesti.

## Testaus omalla koneella

```
python3 -m unittest discover -s tests
python3 build.py --ics tests/sample.ics --out site
```

Avaa sitten `site/index.html` selaimessa. `tests/sample.ics` on keksittyä
esimerkkidataa.
