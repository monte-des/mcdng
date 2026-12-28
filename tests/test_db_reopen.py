"""Safari on the iPad closes MCdng's connection to the device storage (IndexedDB) when the app sat in the
background or the iPad slept; the next save then failed with "Failed to execute 'transaction' on 'IDBDatabase':
The database connection is closing" (the owner's iPad, 28 December 2026). Closing the connections from the page
gives the same error in Chromium. Edits made afterwards must still be saved here and reach Drive, without an
error. A save that fails once is tried again, and an edit made while a save is writing is not reported as saved."""

import asyncio, json
from harness import *
from fakedrive import FakeDrive
from test_drive import device, synced

CLOSE = "() => { MCdng.Mirror.db.current.close(); MCdng.Memory.db.current?.close(); }"
ADD_CODE = """name => {
  const p = MCdng.project;
  p.codes.push({ id: name, name, color: '#2c7446', parentId: null, description: '', origin: 'inductive',
                 archived: false, mergedInto: null, created: p.created, modified: p.created });
  MCdng.Saver.schedule();
}"""


async def main():
    drive = FakeDrive()
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx, pg = await device(b, drive)
        toasts = []
        pg.on('console', lambda m: toasts.append(m.text[6:]) if m.text.startswith('TOAST ') else None)
        await pg.click('.start-actions >> text=New project')
        await pg.click('dialog button >> text=On Google Drive')
        await pg.wait_for_selector('dialog .input')
        await pg.fill('dialog .input', 'Queries_coding'); await pg.keyboard.press('Enter')
        await pg.wait_for_selector('.view-documents:not([hidden])')
        await pg.evaluate("new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => n.classList?.contains('toast') && console.log('TOAST ' + n.textContent)))).observe(document.body, { subtree: true, childList: true })")
        await synced(pg)
        root = next(f['id'] for f in drive.files.values() if f['name'] == 'Queries_coding')

        # The browser closes the connections, as Safari does; then an edit.
        await pg.evaluate(CLOSE)
        raw = await pg.evaluate("() => { try { MCdng.Mirror.db.current.transaction('entries'); return 'open'; } catch (e) { return e.message; } }")
        print('closed connection:', raw)
        assert 'closing' in raw
        await pg.evaluate(ADD_CODE, 'After sleep')
        await synced(pg)
        print('toasts:', toasts)
        assert not [t for t in toasts if 'could not be saved' in t]
        assert json.loads(drive.read('project.json', root))['codes'][-1]['name'] == 'After sleep'

        # A write that fails once (the storage busy) is tried again by itself.
        await pg.evaluate("""() => { const write = MCdng.Mirror.tx.bind(MCdng.Mirror); let failed = false;
          MCdng.Mirror.tx = (...a) => failed ? write(...a) : (failed = true, Promise.reject(new DOMException('Busy', 'AbortError'))); }""")
        await pg.evaluate(ADD_CODE, 'Second try')
        await synced(pg)
        assert not [t for t in toasts if 'could not be saved' in t]
        assert json.loads(drive.read('project.json', root))['codes'][-1]['name'] == 'Second try'

        # An edit made while a save is writing, whose own save is due after that write ends: before, the write
        # marked everything saved and the due save was skipped, so the edit never reached Drive.
        await pg.evaluate("""() => { const write = MCdng.Mirror.tx.bind(MCdng.Mirror);
          MCdng.Mirror.tx = (...a) => new Promise(r => setTimeout(r, 400)).then(() => write(...a)); }""")
        await pg.evaluate(ADD_CODE, 'During a save')
        await pg.wait_for_timeout(750)
        await pg.evaluate(ADD_CODE, 'Right after')
        await pg.wait_for_timeout(2500)
        await synced(pg, timeout=30000)
        names = [c['name'] for c in json.loads(drive.read('project.json', root))['codes']]
        print('codes on Drive:', names)
        assert names[-2:] == ['During a save', 'Right after']
        print('ERRORS', [e for e in errors if 'fake worker' not in e])
        await b.close()

asyncio.run(main())
