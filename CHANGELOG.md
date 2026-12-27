# Top 2000 Frame Art – Fotoveilig 1.1.6

- De live NPO-feed blijft leidend. Datum en eindtijd bepalen of de track nog actueel is (60 seconden tolerantie).
- Bij een onbereikbare of verlopen live-feed: officiële geplande Top 2000-speeltijden, met zichtbaar label "Volgens planning". Dit is een schatting, geen bevestigde live-uitzending. Rond een gepland uurwisselingsgat wordt geen oud nummer als actueel gepresenteerd.
- De officiële lijst wordt bij de start geladen, tijdens de editie elke 30 minuten vernieuwd en na fouten na 120 seconden opnieuw opgevraagd. De laatste geldige lijst blijft in het procesgeheugen.
- Extra informatie: huidige positie, positie vorig jaar, stijging/daling of nieuw/terug. De rang wordt uitsluitend getoond wanneer een live track eenduidig overeenkomt met de officiële lijst of bij de expliciet gemarkeerde planningsbron.
- Albumhoes blijft centraal. Bij ontbrekende hoes wordt de actuele artiest en titel zonder hoes weergegeven.
- Ongebufferde logging, HTTP-verbind/leestime-outs, begrensde asynchrone TV-acties en herpoging na mislukte upload of afwezige Art Mode. De bestaande eigendoms- en verwijdervoorwaarden zijn ongewijzigd.
- Alle bestaande Home Assistant-opties, slug, TV-configuratie, Last.fm-instellingen en beeldbestanden blijven behouden.

## Validatie

15 offline tests geslaagd; bronkeuze (inclusief de verlopen Hurt-melding), rangkoppeling, terugschakelen, planning rond uurwissel, cache, testafbeelding zonder hoes en bescherming van persoonlijke foto's. De echte NPO-HTTP-uitwisseling, Samsung-verbinding en Home Assistant-container zijn nog niet getest. De officiële chartstructuur is via de site gecontroleerd (2.000 unieke posities en geplande tijden).

Dit pakket bevat alleen de gewijzigde bestanden en een offline testbestand; het is geen zelfstandig installeerbare add-on. Voeg de bestanden atomair toe aan de bestaande repository, zonder bestaande resources, dependencies of configuratie te verwijderen. Maak vóór installatie een HA-back-up van de add-on. Controleer na installatie het logboek en het scherm gedurende meerdere nummers.
