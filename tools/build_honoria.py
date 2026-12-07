"""아너리아(칭호) 목록 → wf_mastery_sync/data/honoria.json (+ build_mobile 이 docs/data 로 복사)

이름은 게임 공식 한국어 (warframe-public-export-plus 의 ExportFlavour titleTag + dict.ko.json),
도전 과제 ↔ 아너리아는 ExportChallenges 의 countedRewards, 상점 가격은 ExportVendors, 신디케이트는 ExportSyndicates.
목표 숫자(NEED)와 얻는 법(HOW)은 게임 자료에 없어서 위키 Honoria 페이지(https://wiki.warframe.com/w/Honoria, 2026-12-07)를 보고 직접 적었다.

자동 체크 규칙 (PC honoria.py auto ↔ 휴대폰 docs/app.js honAuto):
  mr 이 있으면 MR ≥ mr, ch(도전 과제 이름들)가 있고 need 가 있으면 그중 하나라도 진행도 ≥ need. need 가 없으면(목표를 모름) 자동 체크 안 함.

사용법: python tools/build_honoria.py <export-plus 폴더>
  export-plus 폴더: ExportChallenges.json, ExportFlavour.json, ExportVendors.json, ExportSyndicates.json, ExportResources.json, dict.ko.json, dict.en.json
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "wf_mastery_sync" / "data" / "honoria.json"

SKIP = {"DeveloperTitle", "IncarnonMasteryTitle"}  # 개발자 전용 · 아직 이름 없는 것
FOUNDER = {"FounderLvl1Title", "FounderLvl2Title", "FounderLvl3Title", "FounderLvl4Title"}  # 파운더 팩 (지금은 못 얻음)

# 도전 과제 목표 숫자 (위키). 1 = 한 번만 하면 됨. 없는 것 = 목표를 모름 → 자동 체크 안 함
NEED = {
    "AirHunterTitleChallenge": 30, "FisherTitleChallenge": 10, "FollieHuntTenTitleChallenge": 10,
    "DefendLyonTitleChallenge": 3, "DefendMarieTitleChallenge": 3, "HotwiredTitleChallenge": 20,
    "HunhullsKillerTitleChallenge": 5, "JammerTitleChallenge": 50, "MinesweeperTitleChallenge": 81,
    "SentientFriendTitleChallenge": 100, "UrielKillerTitleChallenge": 21, "UrielConfessionTitleChallenge": 21,
    "ArcaneCollectorTitleChallenge": 20, "CodaMasteryTitleChallenge": 5, "KuvaMasteryTitleChallenge": 5,
    "TenetMasteryTitleChallenge": 5, "AnimalLoverTitleChallenge": 4, "FollieHuntCompleteTitleChallenge": 5,
    "HardFragmentedTitleChallenge": 6, "HardPeritaTitleChallenge": 6, "HardTankTitleChallenge": 6,
    "VorHardModeTitleChallenge": 6, "PeritaHardModeSoloTitleChallenge": 6,
    "FromOnHigh": 100, "NoWitnesses": 100, "TheCameraAdds100Pounds": 150, "Mercenary2": 5,
    **{k: 1 for k in (
        "AmirCampaignButterfingersTitleChallenge", "AmirCampaignCompleteTitleChallenge", "AmirCampaignLootTitleChallenge",
        "ClemTitleChallenge", "CodaKillerTitleChallenge", "CompleteDescendiaHardcoreTitleChallenge",
        "CompleteDescendiaHarrowTitleChallenge", "CompleteDescendiaUrielTitleChallenge", "CompleteDescendiaWispTitleChallenge",
        "DanteDescendiaTitleChallenge", "DateAmirTitleChallenge", "DateAoiTitleChallenge", "DateArthurTitleChallenge",
        "DateEleanorTitleChallenge", "DateLettieTitleChallenge", "DateLyonTitleChallenge", "DateMarieTitleChallenge",
        "DateQuincyTitleChallenge", "DateRoatheTitleChallenge", "JadeShadows2TitleChallenge", "JadeShadowsTitleChallenge",
        "LichKillerTitleChallenge", "LotusEatersTitleChallenge", "LoverTitleChallenge", "MaduraiBowTitleChallenge",
        "MaxedRailjackTitleChallenge", "MinVelTogetherTitleChallenge", "NaramonBladeTitleChallenge", "OldPeaceTitleChallenge",
        "OraxiaPreyTitleChallenge", "OrbHunterTitleChallenge", "PeritaHardModeTitleChallenge", "SecondDreamTitleChallenge",
        "SisterKillerTitleChallenge", "TheHexCompleteTitleChallenge", "TheHexFinaleTitleChallenge", "TheNewWarTitleChallenge",
        "TitleGaussPrimeChallenge", "TitleGrendelPrimeChallenge", "TitleStyanaxPrimeChallenge", "TitleVorunaPrimeChallenge",
        "UnairuHammerTitleChallenge", "VazarinStaffTitleChallenge", "ZenurikGrimoireTitleChallenge", "FollieHuntOneTitleChallenge",
        "ByDawnsEarlyLight", "ForgedInFire", "Kaboom", "Kill100InMission", "KillPhorid", "SharpShooter", "SolveCipherUnder5Seconds")},
}

# 얻는 법 (아너리아 항목 이름 기준, 위키를 한국어로). 없으면 도전 과제 설명(게임 한국어)이나 상점 가격으로
HOW = {
    "AirHunterTitle": "페리타 반란에서 땅에서 공중 유닛 30기 격추",
    "AmirCampaignAnnoyTitle": "페이블 & 프론티어에서 아미르를 아주 여러 번 귀찮게 하기",
    "AmirCampaignButterfingersTitle": "페이블 & 프론티어에서 특별한 전리품 얻기",
    "AmirCampaignCompleteTitle": "페이블 & 프론티어 캠페인 완료",
    "AmirCampaignLootTitle": "페이블 & 프론티어에서 특별한 전리품 얻기",
    "AnimalLoverTitle": "컨서베이션 엠블럼 4개 모두 얻기",
    "ArcaneCollectorTitle": "아케인 20개를 최대 랭크까지 올리기",
    "ClemTitle": "'말 없는 남자' 퀘스트 완료 (클렘)",
    "CodaKillerTitle": "테크노사이트 코다 처치",
    "CodaMasteryTitle": "코다 무기 5개를 랭크 40까지 올리기",
    "CompleteDescendiaHardcoreTitle": "강철의 길 디센디아 21층을 혼자, 한 번도 죽지 않고 이어서 완료",
    "CompleteDescendiaHarrowTitle": "해로우로 디센디아 21층 모두 완료",
    "CompleteDescendiaUrielTitle": "우리엘로 디센디아 21층 모두 완료",
    "CompleteDescendiaWispTitle": "위습으로 디센디아 21층 모두 완료",
    "DanteDescendiaTitle": "단테로 디센디아 21층 모두 완료",
    "DateAmirTitle": "아미르와 연인 되기", "DateAoiTitle": "아오이와 연인 되기", "DateArthurTitle": "아서와 연인 되기",
    "DateEleanorTitle": "엘레노어와 연인 되기", "DateLettieTitle": "레티와 연인 되기", "DateLyonTitle": "리온과 연인 되기",
    "DateMarieTitle": "마리와 연인 되기", "DateQuincyTitle": "퀸시와 연인 되기", "DateRoatheTitle": "로스와 연인 되기",
    "DefendLyonTitle": "디센디아에서 리온 지키기 3번", "DefendMarieTitle": "디센디아에서 마리 지키기 3번",
    "DuviriKingQuestTitle": "'두비리의 역설' 퀘스트 완료 (왕·여왕 중 하나를 고름)",
    "DuviriQueenQuestTitle": "'두비리의 역설' 퀘스트 완료 (왕·여왕 중 하나를 고름)",
    "EidolonHunterTitle": "아이돌론의 평원에서 아이돌론 모두 처치",
    "FisherTitle": "희귀·전설 물고기를 서로 다른 종류로 10종 잡기",
    "FollieHuntCompleteTitle": "폴리의 사냥에서 지망생 조르바와 코자이의 편지 5통 모두 읽기",
    "FollieHuntOneTitle": "폴리의 사냥 1번 완료", "FollieHuntTenTitle": "폴리의 사냥 10번 완료",
    "HardFragmentedTitle": "조각난 자에게서 어콜레이드 글리프 6개 모두 얻기",
    "HardTankTitle": "H-09 에이펙스에게서 어콜레이드 글리프 6개 모두 얻기",
    "PeritaHardModeSoloTitle": "페리타 반란 '죄인'에게서 어콜레이드 글리프 6개 모두 얻기",
    "PeritaHardModeTitle": "페리타 반란 '죄인' 처치",
    "VorHardModeTitle": "야누스 캡틴 보어에게서 어콜레이드 글리프 6개 모두 얻기",
    "HotwiredTitle": "페리타 반란에서 반란군 셔틀 20대 빼앗기",
    "HunhullsKillerTitle": "헌훌루스 5번 처치",
    "JadeShadows2Title": "'옥빛의 그림자: 성좌들' 퀘스트 완료", "JadeShadowsTitle": "'옥빛의 그림자' 퀘스트 완료",
    "JammerTitle": "페리타 반란에서 통신 중계기 50개 파괴",
    "KalymosTitle": "중앙 쇼핑몰 밀실에서 칼리모스와 어울리기",
    "KuvaMasteryTitle": "쿠바 무기 5개를 랭크 40까지 올리기",
    "LichKillerTitle": "쿠바 리치 처치", "SisterKillerTitle": "파보스의 자매 처치",
    "LotusEatersTitle": "'연꽃을 먹는 자' 퀘스트 완료", "LoverTitle": "프로토프레임과 연인 되기",
    "MaduraiBowTitle": "텍톨리스트 유물로 마두라이의 활 '타라' 얻기", "NaramonBladeTitle": "텍톨리스트 유물로 나라몬의 검 '벡소릭' 얻기",
    "UnairuHammerTitle": "텍톨리스트 유물로 우나이루의 망치 '코그론' 얻기", "VazarinStaffTitle": "텍톨리스트 유물로 바자린의 지팡이 '니드리' 얻기",
    "ZenurikGrimoireTitle": "텍톨리스트 유물로 제누릭의 그리모어 '로라크' 얻기",
    "MaxedRailjackTitle": "레일잭 인트린직 5종 모두 랭크 10",
    "MinVelTogetherTitle": "미네르바와 벨리미르의 사랑 되살리기",
    "MinesweeperTitle": "페리타 반란에서 묻힌 지뢰 81개 찾아 해제 (터뜨리면 안 됨, 방장만 셈)",
    "OldPeaceTitle": "'옛 평화' 퀘스트 완료", "OraxiaPreyTitle": "'섬을 엮는 자'에서 오락시아 처치",
    "OrbHunterTitle": "프로핏-테이커 오브와 익스플로이터 오브 처치",
    "RailjackAshTitle": "레일잭 관련 숨은 도전 과제 (게임·위키 모두 얻는 법 안 나옴)",
    "RailjackGarudaTitle": "레일잭 관련 숨은 도전 과제 (게임·위키 모두 얻는 법 안 나옴)",
    "SecondDreamTitle": "'두 번째 꿈' 퀘스트 완료", "TheNewWarTitle": "'새로운 전쟁' 퀘스트 완료",
    "SentientFriendTitle": "페리타 반란에서 타이포리스트에게 에너지 코어 100개 전달",
    "StickerConquestTitle": "템포럴 아르키메디아에서 필리 픽스 모두 모으기",
    "TenetMasteryTitle": "테넷 무기 5개를 랭크 40까지 올리기",
    "TheHexCompleteTitle": "'헥스' 퀘스트 완료", "TheHexFinaleTitle": "'헥스 피날레' 완료",
    "TitleGaussPrime": "가우스 프라임 얻기", "TitleGrendelPrime": "그렌델 프라임 얻기",
    "TitleStyanaxPrime": "스티아낙스 프라임 얻기", "TitleVorunaPrime": "보루나 프라임 얻기",
    "UrielConfessionTitle": "디센디아에서 로스의 트라우마 기록 21개 모두 듣기", "UrielKillerTitle": "디센디아에서 로스 21번 처치",
    # 도전 과제가 없는 것
    "BOTBEventVendor3Title": "기간 한정 이벤트 (불안정성 분진 100개)",
    "CaliburChicksHighScoreTitle": "칼리버 칙스 2에서 아미르 최고 점수 넘기",
    "CompleteEDAMaxTitle": "엘리트 심층 아르키메디아를 연구 점수 최대로 완료",
    "CompleteETAMaxTitle": "엘리트 템포럴 아르키메디아를 연구 점수 최대로 완료",
    "DogDaysTitle": "기간 한정 이벤트 (나칵 진주 300개)",
    "FounderLvl1Title": "파운더 팩 (지금은 못 얻음)", "FounderLvl2Title": "파운더 팩 (지금은 못 얻음)",
    "FounderLvl3Title": "파운더 팩 (지금은 못 얻음)", "FounderLvl4Title": "파운더 팩 (지금은 못 얻음)",
    "GuardianTitle": "기간 한정: 텔레스토 '로터스의 선물' 알림 보상 (지금은 못 얻음)",
    "MedalRank1Title": "인사인 팩 구매", "MedalRank5Title": "세르비오 V 스포로이 도전 완료",
    "MedalRank9Title": "테넨스 IX 스포로이 도전 완료", "MedalRank13Title": "캐핏 XIII 스포로이 도전 완료",
    "MedalRank17Title": "그란디스 XVII 스포로이 도전 완료", "MedalRank20Title": "그란디스 XX 페리고네 도전 완료",
    "NemesisOfErisTitle": "타우바운드에서 내 그릇(Vessel)과 조율하기",
    "OldPeaceTeaserTitle": "'타우의 역사' 시퀀스 완료",
    "OllieRacerTitle": "올리의 크래쉬 코스를 1분 30초 안에 완료",
    "ReferAFriendTitle": "추천 프로그램으로 텐노 1명 데려오기",
    "RememberTogetherTitle": "얻는 법이 게임·위키 모두 안 나옴",
    "ShadowgrapherEventVendorTitle": "기간 한정 이벤트 (악몽의 넝마 200개)",
    "ShockwaveTitle": "나이트웨이브: 아미르의 쇼크웨이브 랭크 29",
    "ThousandDaysLoginRewardTitle": "1,000일 접속",
    "ValorEventTitle": "기간 한정 이벤트 (용맹의 문장 80개)",
}
VENDOR_KO = {"RoatheHonoriaVendorManifest": ("로스 상점", "La Cathédrale 로스에게서 구매 ('옛 평화' 완료 뒤, 날마다 바뀜)"),
             "HunhowVendorManifest": ("헌하우 상점", "폰티스 탑 헌하우에게서 구매 ('옥빛의 그림자: 성좌들' 완료 뒤)")}
# 가격에 쓰는 것 중 게임 자료로 이름을 못 찾는 것 (위키 Honoria 표 기준)
# 나이트웨이브 시즌 랭크 보상 아너리아 → 필요한 랭크 (위키 Honoria)
NW_RANK = {"ShockwaveTitle": 29}

PRICE_KO = {"/Lotus/Types/Restoratives/SyndicateTeamHealTotem": "분대용 체력 회복 키트 (대형)",
            "/Lotus/Types/Recipes/WarframeRecipes/PriestChassisBlueprint": "해로우 섀시 설계도"}
FOCUS_KO = {"AP_ATTACK": "마두라이", "AP_TACTIC": "나라몬", "AP_WARD": "우나이루", "AP_DEFENSE": "바자린", "AP_POWER": "제누릭"}
EVENT_VENDORS = ("JadeShadowsEventVendorManifest", "ShadowgrapherEventVendorManifest", "WaterFightVendorManifest", "TriadEventVendorManifest")


def load(folder: Path, name: str):
    return json.loads((folder / name).read_text(encoding="utf-8"))


def clean(s: str) -> str:
    """'|TITLE_START|소해정|TITLE_END||BREAK||NAME|' → '소해정'"""
    s = re.sub(r"\|TITLE_(START|END)\|", "", s or "")
    s = re.sub(r"\|[A-Z_]+\|", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def main(folder: Path) -> None:
    ch = load(folder, "ExportChallenges.json")
    fl = load(folder, "ExportFlavour.json")
    ve = load(folder, "ExportVendors.json")
    sy = load(folder, "ExportSyndicates.json")
    res = load(folder, "ExportResources.json")
    ko = load(folder, "dict.ko.json")
    en = load(folder, "dict.en.json")

    def res_name(t: str) -> str:
        if t in PRICE_KO:
            return PRICE_KO[t]
        r = res.get(t) or fl.get(t) or {}
        return ko.get(r.get("name", ""), "") or t.rsplit("/", 1)[-1]

    # 아너리아 → 도전 과제들 (같은 아너리아를 주는 과제가 둘일 수 있음)
    chal: dict[str, list[str]] = {}
    for k, v in ch.items():
        for r in v.get("countedRewards", []):
            if "/Titles/" in r.get("StoreItem", ""):
                chal.setdefault(r["StoreItem"].replace("/StoreItems", ""), []).append(k.rsplit("/", 1)[1])
    # 아너리아 → 상점 (가격)
    shop: dict[str, tuple[str, str]] = {}
    for vk, v in ve.items():
        leaf = vk.rsplit("/", 1)[1]
        for it in v.get("items", []):
            t = it.get("storeItem", "").replace("/StoreItems", "")
            if "/Titles/" not in t:
                continue
            price = " + ".join([f"{res_name(p['ItemType'])} {p['ItemCount']:,}" for p in it.get("itemPrices", [])]
                               + ([f"크레딧 {it['credits']:,}"] if it.get("credits") else []))
            if it.get("focusXpCost"):
                fc = it["focusXpCost"]
                shop[t] = ("포커스", f"{FOCUS_KO.get(fc['polarity'], '')} 포커스 상점: 포커스 {fc['cost']:,}")
            elif leaf in VENDOR_KO:
                group, where = VENDOR_KO[leaf]
                shop[t] = (group, f"{where} · {price}" if price else where)
            elif leaf in EVENT_VENDORS:
                shop[t] = ("이벤트", f"기간 한정 이벤트 상점 · {price}" if price else "기간 한정 이벤트 상점")
    # 아너리아 → 신디케이트 (랭크 5, 평판 5,000). 자동 체크: 프로필 Affiliations 의 Title(랭크)을 진행도 'sy:<태그>' 로
    #  (PC profile.py · Edge Function profile 이 ch 에 같이 넣음) → ch = ['sy:<태그>'], need = 랭크
    synd: dict[str, str] = {}
    synd_ch: dict[str, tuple[str, int]] = {}
    for sk, v in sy.items():
        titles = [t.replace("/StoreItems", "") for t in re.findall(r"/Lotus/(?:StoreItems/)?Types/Items/Titles/[A-Za-z0-9/]+", json.dumps(v))]
        if sk.startswith("RadioLegion"):  # 나이트웨이브 시즌 (랭크 보상) → 글은 HOW, 랭크는 NW_RANK
            for t in titles:
                if t.rsplit("/", 1)[1] in NW_RANK:
                    synd_ch[t] = (f"sy:{sk}", NW_RANK[t.rsplit("/", 1)[1]])
            continue
        name = ko.get(v.get("name", ""), "") or sk
        for t in titles:
            synd[t] = f"{name} 랭크 5 (평판 5,000)"
            synd_ch[t] = (f"sy:{sk}", 5)

    items = []
    for path, v in fl.items():
        if "/Titles/" not in path:
            continue
        leaf = path.rsplit("/", 1)[1]
        if leaf in SKIP:
            continue
        tag = v.get("titleTag", "")
        name_ko, name_en = clean(ko.get(tag, "")), clean(en.get(tag, ""))
        if not name_ko:
            continue
        row = {"id": leaf.lower(), "ko": name_ko, "en": name_en}
        cs = sorted(chal.get(path, []))
        m = re.fullmatch(r"MR(\d+)Title", leaf)
        if m:
            row.update(group="마스터리 랭크", how=f"마스터리 랭크 {m.group(1)} 달성", mr=int(m.group(1)))
        elif leaf in ("DuviriKingQuestTitle", "DuviriQueenQuestTitle"):  # 둘 중 하나만 → 자동 체크 안 함
            row.update(group="도전 과제", how=HOW[leaf])
        elif cs:
            desc = next((ko.get(ch[k2].get("description", ""), "") for k2 in ch if k2.rsplit("/", 1)[1] in cs and ch[k2].get("description")), "")
            row.update(group="도전 과제", how=HOW.get(leaf) or desc or "도전 과제")
            row["ch"] = cs
            needs = [NEED[c] for c in cs if c in NEED]
            if needs:
                row["need"] = min(needs)
        elif path in shop:
            row.update(group=shop[path][0], how=shop[path][1])
        elif path in synd:
            row.update(group="신디케이트", how=synd[path])
        else:
            row.update(group="기타", how=HOW.get(leaf, ""))
        if path in synd_ch and "ch" not in row:
            row.update(ch=[synd_ch[path][0]], need=synd_ch[path][1])
        if leaf in FOUNDER:
            row["founder"] = True
        items.append(row)

    order = {g: i for i, g in enumerate(("마스터리 랭크", "도전 과제", "신디케이트", "로스 상점", "헌하우 상점", "포커스", "이벤트", "기타"))}
    items.sort(key=lambda r: (order.get(r["group"], 99), r.get("mr", 0), r["ko"]))
    ids = [r["id"] for r in items]
    assert len(ids) == len(set(ids)), "아너리아 id 가 겹침"
    OUT.write_text(json.dumps({"source": "warframe-public-export-plus (MIT, Calamity Inc.) · 목표 숫자·얻는 법은 위키 Honoria",
                               "builtAt": date.today().isoformat(), "items": items},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    by = {}
    for r in items:
        by[r["group"]] = by.get(r["group"], 0) + 1
    print(f"{len(items)}개 → {OUT}", by)
    print("얻는 법이 비어 있음:", [r["en"] for r in items if not r.get("how")])
    print("목표를 몰라 자동 체크 안 함:", [r["en"] for r in items if r.get("ch") and "need" not in r])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
