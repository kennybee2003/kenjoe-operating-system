function getBonVivantDailySet(dayOfYear, pools) {
  const d = ((dayOfYear % 365) + 365) % 365;
  const pick = (arr, step = 1, offset = 0) =>
    arr[(d * step + offset) % arr.length];

  return {
    dinner: pick(pools.dinner, 1, 0),
    breakfast: pick(pools.breakfast, 7, 3),
    lunch: pick(pools.lunch, 11, 19),
    tip: pick(pools.tips, 1, 0),
    fridgeAndDeals: pools.fridgeAndDeals[d % pools.fridgeAndDeals.length]
  };
}