# A walkthrough's file

A walkthrough is a file with steps and what must be seen, to be played on a device with no AI. People write it by hand,
programs write it too, and both read the same words.

```yaml
name: Add a note
id: add-a-note
app: com.example.Notes
needs: { state: clean, permissions: { notifications: allow } }
data: { title: Groceries }
steps:
  - press: { button: New note }
  - type: { into: { field: Title }, text: "{title}" }
  - press: { button: Save }
    see: Saved
    gone: { button: Save }
    within: 5s
  - relaunch
  - see: "{title}"
always: [no-crash, no-error-in-log]
```

An editor that knows JSON schemas checks a file while it is written. Put this on its first line:

```yaml
# yaml-language-server: $schema=https://raw.githubusercontent.com/AndrewKochulab/sim-mirror/main/protocol/flows/v1/walkthrough.schema.json
```

## The words

| At the top | |
|---|---|
| `name` (or `title`) | What it is called. The only word a file must have, besides `steps` |
| `id` | What it is known by for ever. Made from the first name, and never changed with it |
| `app`, `on` | The app, and the places it is played on |
| `needs` | How the device must be: `state`, `permissions`, `language`, `region`, `place`, `photos`, `appearance`, `text_size`, `network` |
| `data`, `rows` | Words that fill `{title}` in the steps, and sets of them to play it with one after another |
| `steps` | What is done, and what must be seen |
| `always` | What is true after every step: `no-crash`, `no-error-in-log`, `no-layout-fault`, `not-blank`, `not-stuck` |
| `tags`, `retry`, `why`, `version` | Words to choose it by, how often it is tried again, why it is there, the format's version |
| `parts` | Steps with a name, for `use`: written here, or `{ file: parts/sign-in.yaml }` |

| A step | |
|---|---|
| `press`, `hold`, `hover`, `scroll_to` | One thing |
| `type` | Words where the keyboard is, or `{ into: …, text: … }` |
| `keys`, `swipe`, `drag` | `Enter` or `[Meta+k, Enter]`; `left`, `right`, `up`, `down`, `back`; `{ from: …, to: … }` |
| `open`, `relaunch`, `use` | A link; the app again; a part, with its `data` |
| `see`, `gone` | What must be there, and what must not. Beside what a step does, or a step of its own. `is`, `count` and `value` say more |
| `in`, `within`, `if`, `only`, `why` | Where it is, how long it may take, only when that is there, only on those devices, why |

**A thing** is its whole name, or its kind and name: `Save`, `{ button: Save }`, `{ dialog: true }` for the only one. A
name that ends in `…` begins so. `near` says what it stands beside, and `nth` which of several.

**A secret is a name:** `{ secret: PASSWORD }`. Its value is never in a file, and a file that would hold something that
looks like one is not written. It is typed, and never put into a link.

## How it is read

- **A file with a fault is not played, not even up to the fault.** Every fault is said, each with its line -- of a file with
  more than 100, the first 100. A file has at most 100,000 letters.
- **A file of a newer version is refused whole.**
- **Every value is text.** `on: phone` is a word and never the YAML flag, and `010` is `010`. Anchors, tags and a second
  document in one file are refused.
- **A host can have words of its own.** It names them when it reads a file; they are carried as they are, and not judged.
- **Writing one back changes only what changed.** Comments, blank lines, order and line ends stay.

`sim_mirror.api` has the reader, the writer and the player. None of them needs a device or a Mac:
[Walkthroughs](../../docs/walkthroughs.md) says how one is played, and
[what a part's file holds](../../docs/walkthroughs.md#parts-rows-and-tags).
