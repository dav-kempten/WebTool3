/*
 * Was eine Version gegenüber ihrer Vorgängerin bringt — von Hand gepflegt,
 * neueste zuerst. Die Fußzeile zeigt den Eintrag, dessen Version zur gebauten
 * passt (siehe build-info.ts); fehlt er, bleibt der Infobutton aus.
 *
 * Beim Anheben der Version in package.json also hier einen Eintrag ergänzen,
 * in der Sprache der Leiterinnen und Leiter, nicht in der des Commits. Auch
 * Kleinigkeiten gehören hinein: wer den Knopf drückt, will wissen, was sich
 * geändert hat, und nicht raten, ob eine Abweichung Absicht war.
 */
export interface ReleaseNote {
  version: string;
  changes: string[];
}

export const RELEASE_NOTES: readonly ReleaseNote[] = [
  {
    version: '3.2.1',
    changes: [
      'Bedarf: Neben jedem Bedarf im Dashboard und unter „Jugend“ steht jetzt „Anlegen“. Der Knopf öffnet den Dialog für eine neue Tour oder einen neuen Kurs, die passende Art ist schon gewählt. Ist der Bedarf gedeckt, ist er ausgegraut. Ganzjährige Kurse und Events legen weiterhin nur die an, die das auch bisher durften.',
      'Bedarf „Jugend on Tour“: Was du dort über „Anlegen“ erstellst, ist gleich als „Jugend on Tour“ markiert und zählt mit.',
      'Bedarf: Hat die Geschäftsstelle einen Kommentar hinterlegt, steht er direkt unter dem Bedarf.',
      'Bedarf: Auch Events und Jugend Events können jetzt einen Bedarf haben und werden mitgezählt.',
      'Das Dashboard zählt den Bedarf bei jedem Besuch neu. Was du gerade angelegt hast, ist beim Zurückkommen schon dabei.',
      'Für die Geschäftsstelle: Im Admin haben die Bedarfe ein Feld „Kommentar“ – es ist für alle Angemeldeten sichtbar. Zur Auswahl stehen nur noch Kategorien, für die es einen Bedarf geben kann, sortiert nach Kursen, Touren (Winter, Sommer, ganzjährig) und Events.',
    ],
  },
  {
    version: '3.2.0',
    changes: [
      'Neu: Fragebögen für Interessierte, zuerst für die neue Klettergruppe für Erwachsene. Die Seite braucht keine Anmeldung und ist nur über ihren Link erreichbar. Jede Antwort geht per E-Mail an die Gruppenleitung; wer abgeschickt hat, sieht den ersten Termin.',
      'Für die Geschäftsstelle: Im Admin stehen unter „Fragebögen für Interessierte“ der Link, Empfänger und Termin; unter „Antworten auf Fragebögen“ alle eingegangenen Antworten.',
      'Fragebögen: Unter der Einwilligung steht ein Link zur Datenschutzerklärung der Sektion. Antworten werden sechs Monate nach Eingang automatisch gelöscht; die E-Mail an die Gruppenleitung nennt das Datum.',
      'Fragebogen der Klettergruppe: Bei den Sicherungsgeräten werden Auto-Tuber (Jul², Smart, Click Up …) und Halbautomaten mit Klemmnocke (GriGri, Neox, Pinch …) unterschieden; die Texte sind gegendert. Unten auf der Seite können Interessierte bei Problemen mit dem Formular eine kurze Nachricht an den WebTool-Support schicken. Neu ist die Frage, ob jemand schon in der bisherigen Erwachsenen-Klettergruppe war oder auf der Warteliste stand.',
      'Abrechnung: Unter „Beleg hochladen“ steht jetzt, was angenommen wird – Fotos in jeder Größe, PDFs bis 15 MB (davon die ersten 6 Seiten), höchstens 10 Belege, zusammen mit der Abrechnung komprimiert auf 300 kB.',
      'Für die Geschäftsstelle: Der Admin hat ein neues Aussehen (Jazzmin 4). Nach „Alle … auswählen“ in einer Liste lässt sich die Auswahl wieder aufheben.',
      'Im Hintergrund: Django 6.1 und weitere aktualisierte Pakete.',
    ],
  },
  {
    version: '3.1.1',
    changes: [
      'Vor jeder Abrechnung steht jetzt die Emissionsbilanz der Veranstaltung: wie viele Personen dabei waren, wie ihr angereist seid (je Verkehrsmittel Anzahl und Kilometer), wie oft übernachtet und wie viele Mahlzeiten vegan, vegetarisch oder mit Fleisch gekauft wurden. Leere Felder zählen als 0. Erst wenn du die Bilanz übernommen hast, öffnet sich die Abrechnung; nötig sind der Ort, mindestens eine Person und mehr als 0 km Anreise.',
      'Hat schon jemand aus dem Team abgerechnet, steht seine Emissionsbilanz schon drin – du prüfst sie nur und übernimmst sie. Die Kletterschule braucht keine.',
      'Der Code zum Einreichen landet manchmal im Spam-Ordner. Der Dialog weist jetzt darauf hin; Absender ist django@dav-kempten.de.',
      'Für die Geschäftsstelle: Im Reiter „Abrechnungen“ lädt der Knopf „Emissionsbilanz“ die Bilanz einer Saison als Excel-Datei, aufgeteilt wie die Übersicht der Nachhaltigkeit (Tagestouren, Mehrtagestouren mit und ohne Alpenvereinshütte, jeweils auch mit Öffis).',
    ],
  },
  {
    version: '3.1.0',
    changes: [
      'Abrechnung im WebTool: Durchgeführte oder verschobene Touren und Kurse rechnest du direkt aus der Liste ab. Du bestätigst deine Angaben mit einem Code, den du per E-Mail bekommst; das fertige PDF geht an die Geschäftsstelle und an dich. Eine Unterschrift auf Papier ist nicht mehr nötig, eine IBAN aber Pflicht.',
      'Belege (Fotos oder PDFs) lädst du direkt im Abrechnungsdialog hoch, sie werden an das PDF angehängt. Für eine Übernachtung über 25 €, Bahn/ÖPNV und Sonstiges ist ein Beleg nötig.',
      'Auch Teammitglieder können Touren und Kurse bearbeiten und abrechnen, nicht nur die Leitung.',
      'Auf dem Dashboard gibt es unter „Abrechnen“ das Blanko-Formular für alles, was nicht in den Listen steht, und das Formular für die Kletterschule. Die Kletterschule rechnet nach der Preisliste ab, nicht nach Tagen und Fahrtkosten.',
      'Die Karte „Meine Abrechnungen“ zeigt dir, was noch abzurechnen ist, was eingereicht und was schon ausgezahlt ist. Eine Korrektur startet mit deinen bisherigen Angaben, die alte Fassung bleibt erhalten.',
      'Auch Gruppentermine lassen sich abrechnen, mit den Sätzen für Touren. Events brauchen keine Abrechnung.',
      'Für die Geschäftsstelle: Der neue Reiter „Abrechnungen“ führt jede Abrechnung von „Eingereicht“ über „In Bearbeitung“ und „Rückfrage“ bis „Geprüft“ und „Ausgezahlt“, mit Notizen, Verlauf und CSV-Export. Die Sätze und die Preisliste der Kletterschule pflegt sie im Admin unter „Abrechnung“.',
      'Events haben einen eigenen Bereich. Anlegen und bearbeiten kann sie nur die Geschäftsstelle.',
      'Das Dashboard ist neu geordnet: oben der Schnellzugriff, darunter „Neu anlegen“ und „Abrechnen“, dann die Module. „Meine Touren“ und „Meine Kurse“ zeigen jetzt alle eigenen Termine, auch durchgeführte; Termine aus dem Team tragen den Hinweis „Team“.',
      'Das WebTool passt jetzt auf das Handy: Dashboard, Kopfzeile und alle Listen ordnen sich auf schmalen Bildschirmen als Karten an, nichts scrollt mehr zur Seite.',
      'Die Support-Box auf dem Dashboard sehen nur noch Trainer. In der Menüleiste steht jetzt das DAV-Zeichen aus dem Sektionslogo.',
    ],
  },
  {
    version: '3.0.1',
    changes: [
      'Anmelden geht jetzt über eine eigene Anmeldeseite: Trainer mit ihrer Mitgliedsnummer (so wie sie auf dem DAV-Ausweis steht, mit „/“ oder „-“), die Geschäftsstelle mit Benutzername und Passwort. Danach geht es zum Dashboard oder zu der Seite, die ein Link geöffnet hat. Oben rechts steht, wer angemeldet ist und in welcher Rolle.',
      'Touren, Kurse und Gruppentermine bearbeiten Trainer nur noch im Status „In Arbeit“. Ab „Fertig“ sind alle Felder ausgegraut, dann übernimmt die Geschäftsstelle.',
      'Solange die Geschäftsstelle einen abgegebenen Termin noch nicht freigegeben hat, holst du ihn mit „Wieder bearbeiten“ zurück auf „In Arbeit“.',
      'Gruppentermine haben jetzt wie Touren und Kurse die „Vorschau Homepage“.',
      'Das WebTool schreibt jetzt in Fira Sans, der Schrift von alpenverein.de.',
      'Steht im Treffpunkt einer Tour schon „Treffpunkt:“, erscheint das auf der Homepage und im Programmheft nicht mehr doppelt.',
      'Eine entfernte Vorbesprechung taucht auf der Homepage, im Programmheft und im Ausdruck nicht mehr auf.',
    ],
  },
  {
    version: '3.0.0',
    changes: [
      'Der Trainer-Bereich ist da: Unter „Trainer“ stehen Liste und Detailseite. Jeder Trainer kann dort seinen Steckbrief selbst pflegen, die Geschäftsstelle alle.',
      'Touren, Kurse und Gruppentermine: Der Treffpunkt bietet über den Pfeil neben dem Feld „Alpinzentrum Kempten, Seminarraum“ und „Alpinzentrum Kempten, Parkplatz“ zur Auswahl an. Alles andere lässt sich wie bisher frei eintragen, mit höchstens 75 Zeichen.',
      'Start- und Endzeit lassen sich eintippen oder über den Uhr-Knopf auswählen. Getippte Zeiten werden vereinheitlicht, aus „930“ wird z. B. 09:30.',
      'Auf der Homepage stehen Treffpunkt, Kursort und Übernachtung eines Kurses jetzt beschriftet: beim ersten Termin je in einer eigenen Zeile unter „Termin:“ bzw. „Abfahrt:“, bei den weiteren Terminen in der jeweiligen Terminzeile. Der Kursort erscheint dort jetzt auch bei den weiteren Terminen.',
      'Für die Geschäftsstelle steht im Termin-Dialog eines Kurses unter diesen Feldern, wo sie auf der Homepage landen.',
      'Auf der Homepage, im Programmheft und im Ausdruck heißt es jetzt „Teilnahmegebühr“ statt „Teilnehmergebühr“.',
      'Auf dem Dashboard stehen „Meine Touren“ und „Meine Kurse“ jetzt über dem Bedarf der Saison.',
      'Gruppenleiter, Fachbereichssprecher und Geschäftsstelle können auf dem Dashboard über „Neuer Gruppentermin“ direkt einen Termin anlegen, wie bei Touren und Kursen. Gruppenleiter sehen dabei nur ihre eigenen Gruppen.',
      'Das Feld „Ausgangsort“ im Tourformular heißt jetzt „Ausgangspunkt“, wie auf der Homepage und im Programmheft. Im Programmheft stehen bei Kursen Treffpunkt, Kursort und Übernachtung jetzt so beschriftet wie auf der Homepage.',
      'Kurstermine ohne Start- und Tageszeit zeigen auf der Homepage wieder ihr Datum. Bisher fehlte es dort, und die Zeile begann mit einem Komma.',
      'In Beschreibungen bleiben die üblichen Formatierungen erhalten: Zeilenumbruch, fett, kursiv, Absätze, Listen und Links. Andere HTML-Befehle werden auf der Homepage entfernt, alle übrigen Felder erscheinen dort genau so, wie sie eingetippt wurden.',
      'Start- und Endzeit: Der Uhr-Knopf bietet nur noch Viertelstunden an. Eine Uhrzeit, die sich nicht lesen lässt, wird rot markiert, und darunter steht, wie sie aussehen muss.',
      'Die Terminliste filtert über eine Auswahlliste „Gruppe“ mit allen Gruppen, die Termine haben – statt der festen Knöpfe, in denen manche Gruppen fehlten. Gruppenleiter sehen beim Öffnen gleich ihre eigene Gruppe.',
      'Die Termin-Details von Touren, Kursen und Gruppenterminen sind jetzt gleich aufgebaut und gleich breit. Kurstermine haben jetzt auch Tourenportal-Link und Kartenausschnitt.',
    ],
  },
  {
    version: '2.2.2',
    changes: [
      'Die Termin-Details eines Kurses führen jetzt wie bei den Touren Low Emission Adventure, Gemeinschaftsanreise, Öffentliche Anreise und Alpin-Shuttle — am Haupttermin des Kurses.',
      'Ist das Alpin-Shuttle angehakt, steht der Reservierungswunsch auch beim Kurs unter der Nachricht an die Geschäftsstelle.',
      'Touren und Kurse lassen sich als Übernachtung kennzeichnen: „Übernachtungstour“ bei den Tourenspezifika, „Kurs mit Übernachtung“ bei den Kursspezifika.',
      'Bei mehrtägigen Touren und Kursen fragt die Checkliste vor „Fertig“, ob übernachtet wird und der Haken gesetzt ist.',
      '„Ausdruck“ im Touren- und Kursformular speichert und lädt die Tour bzw. den Kurs mit allen Angaben als PDF im Stil des Programmhefts – zum Abheften. Neu auch für Kurse.',
    ],
  },
  {
    version: '2.2.1',
    changes: [
      'Der Termin-Dialog eines Gruppentermins kennt wieder einen Kurztitel — er steht in der Terminliste und im Programm auf der Homepage; bisher ließ er sich gar nicht eintragen.',
      'Der Kurztitel erscheint in der Terminliste, sobald der Dialog übernommen ist, und nicht erst nach dem Speichern.',
      'Neben dem Kurztitel führt der Dialog jetzt auch Schulungsraum, Gemeinschaftsanreise, Alpin-Shuttle, Gesamtfahrstrecke und die Kartenausschnitt-URL.',
      'Startzeit und Tageszeit schließen sich aus: Die eine sperrt die andere, wie bei Touren und Kursen schon länger.',
      'Ein neuer Gruppentermin lässt sich nur noch auf ein Datum in der Zukunft legen.',
      'Die Fußzeile hat rechts einen Infobutton mit den Änderungen der laufenden Version — den, der diese Liste zeigt.',
    ],
  },
  {
    version: '2.2.0',
    changes: [
      'Angular und PrimeNG auf einen Stand ohne offene Sicherheitshinweise gehoben.',
      'Die Python-Pakete des Servers ebenso aktualisiert.',
      'Die Fußzeile zeigt die Versionsnummer wieder vollständig an (2.1.0 statt 2.1).',
    ],
  },
  {
    version: '2.1.0',
    changes: [
      'Das Dashboard zeigt, was der Saison noch fehlt.',
      'Diese Bedarfsansicht ist in aufklappbare Saison-Blöcke geteilt und als Beta gekennzeichnet.',
      'Sie schaltet am 1. September auf die kommende Saison um, nicht erst später.',
      'Neuer Support-Kasten auf dem Dashboard, um Probleme zu melden — mit der Feldaufteilung der übrigen Formulare.',
      'Die Überschrift des Support-Kastens fluchtet mit seinen Feldern und benennt, was mitgeschickt wird.',
      'Der Support-Kasten lässt sich zuklappen; die Fußzeile ist signiert.',
      'Das Kursformular hat das Feld „Kursort“ zurück.',
      'Die Saison beginnt am 1. Dezember statt am 1. Januar.',
      'Das Einrichten der Voraussetzungen nennt beim Durchlauf die internen Themen, die es überspringt.',
    ],
  },
] as const;
