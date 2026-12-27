# Top 2000 Frame Art – Fotoveilig 1.1.9

- Alleen de achtergrond van de ranginformatie (huidig nummer) krijgt een nog transparantere donkere tint van 10% in plaats van 35%. De achtergrond achter "Hierna gepland" behoudt de goedgekeurde weergave (35% tint en dezelfde vervaging).
- Tekst, rang, kleurgebruik, albumhoezen, afspeeldetectie, synchronisatie, TV-acties en fotobeveiliging ongewijzigd.
- 30 offline tests geslaagd; de ongewijzigde onderste kaart is ook pixelgewijs vergeleken. Beoordeling op de echte tv volgt.

---

# Top 2000 Frame Art – Fotoveilig 1.1.8

- Op verzoek: de bestaande informatiekaart is nog transparanter (35% donkere tint in plaats van 65%) en de achtergrond is minder sterk vervaagd. Een subtiele donkere tekstcontour behoudt de leesbaarheid.
- Ranginformatie, aanduiding "Hierna gepland", albumhoes, bronselectie, synchronisatie, TV-verbinding en fotobeveiliging zijn ongewijzigd.
- 27 lokale tests geslaagd; nieuwe transparantie en tekstcontour gecontroleerd. De echte schermweergave moet nog worden beoordeeld.

---

# Top 2000 Frame Art – Fotoveilig 1.1.7

- Zachtere, halftransparante rangkaart met een subtiel vervaagde achtergrond.
- De tekst "Volgens planning" op het tv-scherm is vervangen door "Hierna gepland", met de artiest en titel van het volgende geplande nummer. De bronstatus blijft in het logboek staan. De aankondiging is ook zichtbaar bij een werkende livebron, indien de officiële lijst beschikbaar is.
- Bij ontbrekende planning of na het laatste nummer wordt geen volgend nummer verzonnen. Bij een uurwisselingspauze kan het volgende geplande nummer al worden getoond.
- De controlecyclus, selectie van het actuele nummer, netwerk-time-outs, configuratie en fotobeveiliging zijn ongewijzigd.
- 25 lokale tests geslaagd; de nieuwe vormgeving is nog niet op de echte TV getest.

---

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
