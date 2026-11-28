# YouTube koppelen aan de site

Eenmalig, ongeveer 30 minuten. Daarna zet `.github/workflows/video.yml` elke vrijdag zelf de weekvideo op YouTube
als Short (zie `tools/video.py`). Je hoeft nooit zelf te uploaden.

## 1. YouTube-kanaal maken

1. Ga naar <https://www.youtube.com> en log in met het Google-account waarmee je NijmegenOnline beheert.
2. Profielfoto rechtsboven → *Kanaal maken* (of *Een kanaal maken*). Naam: **NijmegenOnline**.
3. Zet het logo als profielfoto en `https://www.nijmegenonline.nl` als link in de kanaalinfo.

## 2. Google Cloud-project met de YouTube API

1. Ga naar <https://console.cloud.google.com> met hetzelfde account → bovenaan *Project selecteren* → *Nieuw project*.
   Naam: `NijmegenOnline video`.
2. *API's en services* → *Bibliotheek* → zoek **YouTube Data API v3** → *Inschakelen*.
3. *API's en services* → *OAuth-toestemmingsscherm* (Google Auth Platform) → *Aan de slag*:
   - App-naam: `NijmegenOnline video`, ondersteuningsmail: je eigen adres.
   - Doelgroep: **Extern**.
   - Contactgegevens: je eigen adres → *Maken*.
4. Daar onder *Doelgroep* → **App publiceren** (status "In productie"). Belangrijk: in de status "Testen" werkt de
   koppeling maar 7 dagen. Google hoeft de app niet te controleren, je ziet straks alleen een waarschuwing.
5. *Clients* → *Client maken* → type **Webapplicatie**, naam `site`. Bij *Geautoriseerde omleidings-URI's*:
   `https://developers.google.com/oauthplayground` → *Maken*. Bewaar de **client-ID** en het **clientgeheim**.

## 3. Toestemming geven (de refresh token)

1. Ga naar <https://developers.google.com/oauthplayground>.
2. Tandwiel rechtsboven → vink **Use your own OAuth credentials** aan → vul client-ID en clientgeheim in.
3. Links bij *Input your own scopes*: `https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly`
   → *Authorize APIs*.
4. Kies het account en het kanaal NijmegenOnline. Bij "Google heeft deze app niet geverifieerd": *Geavanceerd* →
   *Ga naar NijmegenOnline video* → *Doorgaan*.
5. *Exchange authorization code for tokens* → kopieer de **Refresh token**.

## 4. In GitHub zetten

GitHub → deze repository → *Settings* → *Secrets and variables* → *Actions* → *New repository secret*:

- `YOUTUBE_CLIENT_ID`
- `YOUTUBE_CLIENT_SECRET`
- `YOUTUBE_REFRESH_TOKEN`

## 5. Google-controle aanvragen (anders blijven video's privé)

Google zet video's die via een eigen, nog niet gecontroleerd API-project worden geüpload altijd op **privé**. Daarom
staat `"youtube": false` in `data/video-instellingen.json` tot de controle rond is.

1. Vul het formulier in: <https://support.google.com/youtube/contact/yt_api_form> → *YouTube API Services - Audit and
   Quota Extension Form*.
2. Wat je invult: projectnummer (Cloud Console → projectinstellingen), "Uploads our own weekly short video with local
   events to our own channel NijmegenOnline. No other users." en de link naar het kanaal.
3. Google antwoordt per mail (meestal binnen een paar weken). Daarna: zet `"youtube": true` (of vraag Claude dat te
   doen). Vanaf de volgende vrijdag gaat de video vanzelf online.

## Als het misgaat

- Mislukt een run, dan stuurt GitHub een mail over de mislukte workflow. Staat er "YouTube-token werkt niet", doe dan
  stap 3 opnieuw en vervang het secret `YOUTUBE_REFRESH_TOKEN`.
- De video van elke run staat 30 dagen onder de run (*Actions* → *Video* → de run → *Artifacts*).
