/** 東証の休み（土日・祝日・年末年始）。更新が止まっているかの判断に使う */

const pad = (n: number) => String(n).padStart(2, '0');
const key = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const cache = new Map<number, Set<string>>();

/** その年の祝日（2020 年以降の決まりごと。春分・秋分は 2099 年まで使える計算式） */
export function holidays(y: number): Set<string> {
  const hit = cache.get(y);
  if (hit) return hit;
  const nthMonday = (m: number, n: number) => 1 + ((8 - new Date(y, m - 1, 1).getDay()) % 7) + (n - 1) * 7;
  const equinox = (base: number) => Math.floor(base + 0.242194 * (y - 1980)) - Math.floor((y - 1980) / 4);
  const base = [
    [1, 1], [1, nthMonday(1, 2)], [2, 11], [2, 23], [3, equinox(20.8431)], [4, 29], [5, 3], [5, 4], [5, 5],
    [7, nthMonday(7, 3)], [8, 11], [9, nthMonday(9, 3)], [9, equinox(23.2488)], [10, nthMonday(10, 2)], [11, 3], [11, 23],
  ].map(([m, d]) => new Date(y, m - 1, d));
  const set = new Set(base.map(key));
  const next = (d: Date, n = 1) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
  for (const d of base) {
    // 日曜の祝日は、次の祝日でない日が振替休日。祝日にはさまれた平日も休み
    if (d.getDay() === 0) {
      let s = next(d);
      while (set.has(key(s))) s = next(s);
      set.add(key(s));
    }
    const mid = next(d);
    if (mid.getDay() !== 0 && !set.has(key(mid)) && base.some((x) => key(x) === key(next(d, 2)))) set.add(key(mid));
  }
  cache.set(y, set);
  return set;
}

export function isMarketClosed(d: Date): boolean {
  const wd = d.getDay();
  const md = (d.getMonth() + 1) * 100 + d.getDate();
  return wd === 0 || wd === 6 || md === 1231 || md <= 103 || holidays(d.getFullYear()).has(key(d));
}
