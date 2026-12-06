"""A Drive project whose copy on the iPad was stored by an older MCdng as Blobs, which Safari can lose: reading
one then fails with "The object can not be found here" (the owner's iPad, 6 December 2026). Here a lost Blob is
simulated by making reading it fail that way. The project must open anyway: a readable old copy becomes data,
a lost one comes again from Drive, and when project.json was also changed on the other device there is nothing
to choose, so Drive's version opens without the question."""

import asyncio, json
from harness import *
from fakedrive import FakeDrive
from test_drive import device, synced

# Turns the device's copy into the old format: contents as Blobs. project.json becomes an unsent change whose
# Blob is lost; the other files stay readable.
OLD_FORMAT = """async () => {
  const db = await new Promise((ok, ko) => { const r = indexedDB.open('mcdng-drive', 1); r.onsuccess = () => ok(r.result); r.onerror = () => ko(r.error); });
  const all = await new Promise(ok => { const r = db.transaction('entries').objectStore('entries').getAll(); r.onsuccess = () => ok(r.result); });
  const tx = db.transaction('entries', 'readwrite');
  let lost = 0;
  for (const e of all) {
    if (e.dir || !e.data) continue;
    const { data, ...rest } = e;
    if (e.path === 'project.json') {
      // 7777 bytes: the size the page below treats as a lost file.
      tx.objectStore('entries').put({ ...rest, blob: new Blob([new Uint8Array(7777)]), dirty: true, rev: e.rev + 1 });
      lost++;
    } else {
      tx.objectStore('entries').put({ ...rest, blob: new Blob([data]) });
    }
  }
  await new Promise(ok => { tx.oncomplete = ok; });
  db.close();
  return lost;
}"""
LOSE = """
const read = Blob.prototype.arrayBuffer;
Blob.prototype.arrayBuffer = function () {
  return this.size === 7777 ? Promise.reject(new DOMException('The object can not be found here.', 'NotFoundError')) : read.call(this);
};
"""
FORMATS = """async () => {
  const db = await new Promise(ok => { const r = indexedDB.open('mcdng-drive', 1); r.onsuccess = () => ok(r.result); });
  const all = await new Promise(ok => { const r = db.transaction('entries').objectStore('entries').getAll(); r.onsuccess = () => ok(r.result); });
  db.close();
  return all.filter(e => !e.dir).map(e => [e.path, e.data ? 'data' : e.blob ? 'blob' : 'none', e.dirty]);
}"""


async def main():
    drive = FakeDrive()
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx, pg = await device(b, drive)
        await pg.click('.start-actions >> text=New project')
        await pg.click('dialog button >> text=On Google Drive')
        await pg.wait_for_selector('dialog .input')
        await pg.fill('dialog .input', 'Queries_coding'); await pg.keyboard.press('Enter')
        await pg.wait_for_selector('.view-documents:not([hidden])')
        await pg.set_input_files('.view-documents input[type=file]', ['smith2021.pdf', 'notes_2020.txt'])
        await pg.wait_for_function("document.querySelectorAll('.doc-table tbody tr').length === 2", timeout=30000)
        await synced(pg)
        root = next(f['id'] for f in drive.files.values() if f['name'] == 'Queries_coding')

        # The copy on the iPad as an older MCdng stored it, with project.json lost; the Mac changes the project.
        await pg.evaluate("MCdng.App.close()")
        await pg.wait_for_selector('.start-actions')
        print('project.json made lost:', await pg.evaluate(OLD_FORMAT))
        other = json.loads(drive.read('project.json', root))
        other['codes'].append({'id': 'mac', 'name': 'Added on the Mac', 'color': '#2c7446', 'parentId': None,
                               'description': '', 'origin': 'inductive', 'archived': False, 'mergedInto': None,
                               'created': other['created'], 'modified': other['created']})
        drive.set_content(drive.find('project.json', root)['id'], json.dumps(other, indent=1))

        # Reopening, as on the iPad: no question, no error, Drive's version.
        await ctx.add_init_script(LOSE)
        await pg.reload()
        seen = []
        pg.on('console', lambda m: seen.append(m.text) if 'TOAST' in m.text else None)
        await pg.evaluate("new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => n.classList?.contains('toast') && console.log('TOAST ' + n.textContent)))).observe(document.body, { subtree: true, childList: true })")
        await pg.click('.start-actions .btn.primary')
        await pg.wait_for_selector('.nav', timeout=20000)
        await pg.wait_for_timeout(500)
        dialogs = await pg.eval_on_selector_all('dialog[open]', 'ds => ds.map(d => d.innerText)')
        toasts = [t[6:] for t in seen]
        names = await pg.evaluate("MCdng.project.codes.map(c => c.name)")
        print('override active:', await pg.evaluate("new Blob([new Uint8Array(7777)]).arrayBuffer().then(() => 'no', e => e.name)"))
        print('dialogs:', dialogs, '| toasts:', toasts)
        print('codes:', names)
        assert not dialogs and 'Added on the Mac' in names
        assert any('could not be read' in t for t in toasts)

        # The papers still open, and every file is kept as data from now on.
        await pg.click('.nav >> text=Coding')
        await pg.select_option('.doc-picker', label=await pg.evaluate("[...document.querySelectorAll('.doc-picker option')].find(o=>o.text.startsWith('Smith')).text"))
        await pg.wait_for_selector('.text-layer span', timeout=20000)
        await pg.wait_for_function("!MCdng.Sync.downloads", timeout=20000)
        await synced(pg)
        formats = await pg.evaluate(FORMATS)
        print('files on the device:', formats)
        assert not [p_ for p_, f, _ in formats if f == 'blob' and not p_.startswith('backups/')]
        assert json.loads(drive.read('project.json', root))['codes'][-1]['name'] == 'Added on the Mac'
        print('ERRORS', [e for e in errors if 'fake worker' not in e and 'ERR_INTERNET_DISCONNECTED' not in e])
        await b.close()

asyncio.run(main())
