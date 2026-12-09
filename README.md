# Cerato Lux

Početni MVP za dnevne izveštaje sa gradilišta. Interfejs je na srpskom latinicom i prilagođen telefonu i računaru.

## Biblioteke

Frontend koristi isti osnovni stack kao `cerato-crm`: React 19, Vite 6, `@vitejs/plugin-react` i `@untitledui/icons`. Backend koristi FastAPI, Uvicorn i SQLAlchemy 2. Baza može biti SQLite za lokalni početak ili PostgreSQL preko `psycopg`. `python-dotenv` učitava lokalnu konfiguraciju, a Pillow optimizuje fotografije.

CRM-ove Tiptap dodatke, `openpyxl`, `cryptography` i `nh3` nisam preneo zato što MVP nema editor imejlova, Excel uvoz/izvoz, šifrovanje CRM podataka niti prikaz HTML poruka. PDF izvoz radi kroz dijalog za štampu u pregledaču: izaberi „Sačuvaj kao PDF”.

## Pokretanje

Potrebni su Python 3.11 ili noviji i Node.js 20 ili noviji.

```bash
./start.sh
```

Prvi start kreira `.env`, Python virtuelno okruženje, instalira zavisnosti i pokreće oba servisa. Otvori [http://127.0.0.1:5173](http://127.0.0.1:5173). API dokumentacija je na [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). Baza i fotografije ostaju lokalno u repozitorijumu (`cerato_lux.db` i `backend/uploads/`).

## PostgreSQL

Za lokalni SQLite nije potrebna dodatna konfiguracija. Za PostgreSQL promeni `DATABASE_URL` u `.env`, na primer:

```env
DATABASE_URL=postgresql+psycopg://cerato_lux:lozinka@localhost:5432/cerato_lux
UPLOAD_DIR=backend/uploads
```

Pre prvog starta napravi bazu `cerato_lux` i odgovarajućeg korisnika. Tabele se kreiraju pri pokretanju API-ja.

## Funkcionalnosti MVP-a

- Gradilišta sa nazivom, adresom i gradom; poslednji datum izveštaja na kartici.
- Imenik radnika sa zanimanjem i arhiviranjem; ponovo upotrebljive ekipe.
- Dnevni izveštaj po gradilištu i datumu. Jedan izveštaj po gradilištu dnevno; postojeći se uređuje.
- Izbor sačuvane ekipe, predlog radnika iz prethodnog izveštaja i potvrda/izmena prisutnih; automatsko brojanje ili ručni ukupan broj.
- Broj vozila, opis radova, napomene, fotografije, nacrt i slanje.
- Objedinjena istorija sa pretragom, filterima datuma/gradilišta/statusa/fotografija i sortiranjem.
- Pregled pojedinačnog izveštaja i štampa u PDF.
- Prikaz „Gazda · pregled” za demonstraciju read-only interfejsa.
- Vremenski podaci iz Open-Meteo geokodiraju adresu gradilišta i prikazuju aktuelne uslove. Lokacija se uvek dobija iz profila gradilišta, nikad iz fotografije. Stariji izveštaji prihvataju ručni unos uslova.

## Ograničenja ove MVP verzije

Ovo je lokalni prototip bez prijave korisnika. Pre umreženog ili javnog korišćenja treba dodati pravu autentifikaciju i dozvole na serveru; izbor prikaza rukovodioca/gazde u MVP-u je samo demonstracija interfejsa. Fotografije se čuvaju na lokalnom disku, a za više uređaja treba postaviti zajednički storage. Prognoza zavisi od internet veze i geokodiranja adrese. Offline rad i automatski podsetnici nisu deo prve verzije.

Vremenske podatke pruža [Open-Meteo](https://open-meteo.com/en/docs); geokodiranje koristi [Open-Meteo Geocoding API](https://open-meteo.com/en/docs/geocoding-api). Njihovi uslovi korišćenja važe za stvarno korišćenje aplikacije.
