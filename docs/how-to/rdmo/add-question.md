# How to Create a New Question

The screenshot below (taken in RDMO 2.4.4) shows the form for creating a new
question.  The numbered fields are explained in the sections that follow.

![RDMO — create new question form](img/add_question.svg)

**① URI prefix** — The base URI that scopes all items belonging to a particular source. For MaRDMO-specific items this is: `https://rdmo.mardi4nfdi.de/terms`

**② URI path** — The path that uniquely identifies this question within the prefix. For MaRDMO questions this always starts with `mardmo`, followed by the entity class and a key, e.g. `mardmo/model/id`. Together with the prefix this yields the full URI `https://rdmo.mardi4nfdi.de/terms/questions/mardmo/model/id`.

**③ Is collection** — If enabled, several answers can be provided for this question. Here: not a collection.

**④ Is optional** — Optional questions are not counted in the progress bar when left unanswered. Here: not optional.

**⑤ Question text** — The question displayed to users, in English and German. Here:

- **English:** `Select a Mathematical Model!`
- **German:** `Wählen Sie ein mathematisches Modell aus.`

**⑥ Help text** — Additional guidance shown to users alongside the question. Accepts HTML formatting, provided in English and German. Here:

**English:**

```html
<p>In the dropdowns, each item shows a label with its source (mardi: MaRDI Portal, wikidata: Wikidata, project: this documentation), its name in bold and its description below it.</p>

<p>To use an existing mathematical model as a template, select it and, once its information has been added, choose <em>new item</em>: the information stays, the reference to the source is removed. Then give the new mathematical model its own name and short description.</p>
```

**German:**

```html
<p>In den Auswahllisten zeigt jeder Eintrag ein Kennzeichen seiner Herkunft (mardi: MaRDI Portal, wikidata: Wikidata, project: diese Dokumentation), seinen Namen fett und darunter seine Beschreibung.</p>

<p>Um ein bestehendes mathematisches Modell als Vorlage zu verwenden, wählen Sie es aus und wählen Sie, sobald seine Angaben übernommen sind, <em>new item</em>: Die Angaben bleiben, der Bezug zur Quelle wird entfernt. Geben Sie dem neuen Modell dann einen eigenen Namen und eine eigene Kurzbeschreibung.</p>
```

**⑦ Attribute** — The attribute this question is linked to. An existing attribute can be selected or a new one created (see [How to Create a New Attribute](add-attribute.md)). Here: `https://rdmo.mardi4nfdi.de/terms/domain/model/id`

**⑧ Widget type** — Controls the input element shown to the user. *Select Dropdown* provides a dropdown with autocomplete; other options include Text, Checkboxes, and more. Here: Select Dropdown.

**⑨ Value type** — The expected data type of the answer, e.g. Text, Integer, Float. When `PROJECT_VALUES_VALIDATION = True` is set in the configuration, answers of the wrong format result in a validation error and cannot be saved; this flag defaults to `False`. Here: Text.

**⑩ Conditions and optionsets** — One or more conditions or optionsets can be attached to a question. Existing entries can be selected or new ones created (see [How to Create a New Condition](add-condition.md) and [How to Create a New Optionset](add-optionset.md)). Here: `https://rdmo.mardi4nfdi.de/terms/options/model` as optionset.
