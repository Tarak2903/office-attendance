import { csvCell, toCsv } from './admin';
import { formatMinutes, isoDateInTz } from '../core/time';
import { checkPassword } from '../shared/password-rules';

describe('CSV export', () => {
  it('quotes cells and neutralises formulas', () => {
    expect(csvCell('bob')).toBe('"bob"');
    expect(csvCell('a"b')).toBe('"a""b"');
    expect(csvCell('=HYPERLINK("x")')).toBe('"\'=HYPERLINK(""x"")"');
    expect(csvCell(null)).toBe('""');
  });

  it('builds a report', () => {
    const csv = toCsv(
      {
        date: '2026-12-01',
        present: 1,
        signedOut: 0,
        items: [{ workDate: '2026-12-01', username: 'bob', signInAt: 'x', status: 'SIGNED_IN' }],
      },
      (iso) => (iso ? '09:00' : ''),
    );
    expect(csv.split('\r\n')[1]).toBe('"2026-12-01","bob","09:00","","","SIGNED_IN"');
  });
});

describe('helpers', () => {
  it('formats minutes', () => {
    expect(formatMinutes(513)).toBe('8h 33m');
    expect(formatMinutes(null)).toBe('—');
  });

  it('computes the date in the office time zone', () => {
    expect(isoDateInTz(new Date('2026-03-10T18:31:00Z'), 'Asia/Kolkata')).toBe('2026-03-11');
  });

  it('checks the password policy', () => {
    expect(checkPassword('Str0ng!Password', 'Str0ng!Password').every((r) => r.ok)).toBe(true);
    expect(checkPassword('short', 'short').filter((r) => !r.ok).length).toBeGreaterThan(0);
  });
});
