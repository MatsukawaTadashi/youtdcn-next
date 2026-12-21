class SlkData:
    def __init__(self, slk_collection):
        self.slk = slk_collection
        self.abilities = slk_collection["unitabilities"]
        self.ability_buffs = {}
        if "abilitydata" in slk_collection:
            abil_slk = slk_collection["abilitydata"]
            for row in abil_slk.res:
                abil = abil_slk.get(row, 1)
                if not abil:
                    continue
                buffs = set()
                for col in (33, 53, 73, 93):
                    v = abil_slk.get(row, col)
                    if v and v != "_":
                        for b in v.split(","):
                            b = b.strip()
                            if b and b != "_":
                                buffs.add(b)
                if buffs:
                    self.ability_buffs[abil] = buffs

    def find_towers(self) -> dict:
        towers = {}
        abil_cnt = {}
        for row in self.abilities.res:
            uid = self.abilities.get(row, 1)
            if uid is None:
                continue
            abil_raw = self.abilities.get(row, 5)
            abil = [] if abil_raw in (None, "_") else abil_raw.split(",")
            if "XSEL" not in abil:
                continue
            towers[uid] = set(abil)
            for a in abil:
                abil_cnt[a] = abil_cnt.get(a, 0) + 1
        basic = {a for a, n in abil_cnt.items() if n > 1}
        basic |= {a for a in abil_cnt if a.startswith("A00")}
        for uid in towers:
            towers[uid] -= basic
        return towers

    def buffs_of(self, abil_set) -> set:
        out = set()
        for a in abil_set:
            out |= self.ability_buffs.get(a, set())
        return out

    def expand_refs(self, ref: set) -> set:
        for row in self.abilities.res:
            uid = self.abilities.get(row, 1)
            if uid in ref:
                ab = self.abilities.get(row, 5)
                if ab and ab != "_":
                    ref.update(x.strip() for x in ab.split(",") if x.strip())
        if "itemdata" in self.slk:
            slk = self.slk["itemdata"]
            for row in slk.res:
                uid = slk.get(row, 1)
                if uid in ref:
                    ab = slk.get(row, 8)
                    if ab and ab != "_":
                        ref.update(x.strip() for x in ab.split(",") if x.strip())
        for abil, buffs in self.ability_buffs.items():
            if abil in ref:
                ref.update(buffs)
        return ref
