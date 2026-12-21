/**
 * Website Contact Scraper -> Google Sheet receiver.
 *
 * In your Google Sheet: Extensions > Apps Script, paste this file, set KEY,
 * then Deploy > New deployment > Web app (Execute as: Me, Who has access: Anyone).
 * Run the scraper with:  --webhook <Web app URL> --webhook-key <KEY>
 */
const KEY = 'CHANGE-ME';

function doPost(e) {
  const d = JSON.parse(e.postData.contents);
  if (d.key !== KEY) return out({ ok: false, error: 'wrong key' });
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(d.tab);
  if (!sh) sh = ss.insertSheet(d.tab);
  if (d.reset) sh.clear();
  if (sh.getLastRow() === 0 && d.header && d.header.length) {
    sh.appendRow(d.header);
    sh.getRange(1, 1, 1, d.header.length).setFontWeight('bold').setBackground('#1F4E78').setFontColor('#FFFFFF');
    sh.setFrozenRows(1);
  }
  if (d.rows && d.rows.length) {
    sh.getRange(sh.getLastRow() + 1, 1, d.rows.length, d.rows[0].length).setValues(d.rows);
  }
  if (d.last) {
    const prio = d.header ? d.header.indexOf('Lead Priority') : -1;
    if (prio >= 0 && sh.getLastRow() > 1) {
      const rng = sh.getRange(2, prio + 1, sh.getLastRow() - 1, 1);
      const colors = { Hot: '#F8696B', Warm: '#FFD966', Cold: '#D9E1F2' };
      rng.setBackgrounds(rng.getValues().map(r => [colors[r[0]] || '#FFFFFF']));
    }
    const blank = ss.getSheetByName('Sheet1');
    if (blank && ss.getSheets().length > 1 && blank.getLastRow() === 0) ss.deleteSheet(blank);
  }
  return out({ ok: true, rows: sh.getLastRow() - 1, url: ss.getUrl() });
}

function out(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}
