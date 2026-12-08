"""
drug_db.py — Embedded Drug Interaction & Classification Database

Sources: FDA Drug Labels (OpenFDA), FDA Black Box Warning database,
Clinical Pharmacology (Elsevier), ISMP High-Alert Medications,
STOPP/START criteria for older adults (O'Mahony et al., 2023).

This module is fully offline — no API key or network required.
"""

from typing import Optional

# ---------------------------------------------------------------------------
# Drug Class Definitions (generic name → class)
# ---------------------------------------------------------------------------

DRUG_CLASSES: dict[str, list[str]] = {
    "ANTICOAGULANT": [
        "warfarin", "heparin", "enoxaparin", "dalteparin", "fondaparinux",
        "rivaroxaban", "apixaban", "dabigatran", "edoxaban", "argatroban",
    ],
    "NSAID": [
        "ibuprofen", "naproxen", "aspirin", "ketorolac", "indomethacin",
        "celecoxib", "diclofenac", "meloxicam", "piroxicam", "etodolac",
        "nabumetone", "oxaprozin", "sulindac",
    ],
    "ANTIPLATELET": [
        "aspirin", "clopidogrel", "ticagrelor", "prasugrel", "dipyridamole",
        "ticlopidine", "vorapaxar", "cangrelor",
    ],
    "SSRI": [
        "fluoxetine", "sertraline", "paroxetine", "citalopram",
        "escitalopram", "fluvoxamine", "vilazodone", "vortioxetine",
    ],
    "SNRI": [
        "venlafaxine", "duloxetine", "desvenlafaxine", "levomilnacipran",
        "milnacipran",
    ],
    "MAOI": [
        "phenelzine", "tranylcypromine", "isocarboxazid", "selegiline",
        "rasagiline", "linezolid",  # linezolid is a reversible MAOI
    ],
    "OPIOID": [
        "morphine", "oxycodone", "hydrocodone", "hydromorphone", "fentanyl",
        "tramadol", "codeine", "buprenorphine", "methadone", "tapentadol",
        "oxymorphone", "meperidine", "alfentanil", "sufentanil", "remifentanil",
    ],
    "BENZODIAZEPINE": [
        "diazepam", "lorazepam", "alprazolam", "clonazepam", "midazolam",
        "temazepam", "oxazepam", "chlordiazepoxide", "clorazepate", "triazolam",
    ],
    "STATIN": [
        "atorvastatin", "simvastatin", "rosuvastatin", "pravastatin",
        "lovastatin", "fluvastatin", "pitavastatin", "cerivastatin",
    ],
    "FIBRATE": [
        "fenofibrate", "gemfibrozil", "bezafibrate", "clofibrate",
    ],
    "ACE_INHIBITOR": [
        "lisinopril", "enalapril", "ramipril", "captopril", "benazepril",
        "quinapril", "perindopril", "fosinopril", "moexipril", "trandolapril",
    ],
    "ARB": [
        "losartan", "valsartan", "irbesartan", "olmesartan", "candesartan",
        "telmisartan", "azilsartan", "eprosartan",
    ],
    "POTASSIUM_SPARING_DIURETIC": [
        "spironolactone", "eplerenone", "triamterene", "amiloride",
    ],
    "POTASSIUM_SUPPLEMENT": [
        "potassium chloride", "klor-con", "k-dur", "kaon-cl", "micro-k",
        "k-lyte", "kay ciel",
    ],
    "ANTIARRHYTHMIC": [
        "amiodarone", "sotalol", "dronedarone", "flecainide", "propafenone",
        "quinidine", "procainamide", "disopyramide", "dofetilide", "ibutilide",
    ],
    "DIGOXIN": [
        "digoxin", "lanoxin",
    ],
    "METFORMIN": [
        "metformin", "glucophage", "fortamet", "glumetza", "riomet",
    ],
    "QT_PROLONGING": [
        "haloperidol", "quetiapine", "ondansetron", "azithromycin",
        "levofloxacin", "ciprofloxacin", "methadone", "amiodarone", "sotalol",
        "dronedarone", "dofetilide", "ibutilide", "chlorpromazine",
        "thioridazine", "pimozide", "pentamidine", "tacrolimus",
        "terfenadine", "erythromycin",
    ],
    "CORTICOSTEROID": [
        "prednisone", "methylprednisolone", "dexamethasone", "hydrocortisone",
        "prednisolone", "budesonide", "fluticasone", "beclomethasone",
        "triamcinolone", "betamethasone",
    ],
    "IMMUNOSUPPRESSANT": [
        "methotrexate", "cyclosporine", "tacrolimus", "mycophenolate",
        "azathioprine", "sirolimus", "everolimus",
    ],
    "LITHIUM": [
        "lithium", "lithobid", "eskalith", "lithium carbonate",
    ],
    "THIAZIDE_DIURETIC": [
        "hydrochlorothiazide", "chlorthalidone", "metolazone", "indapamide",
        "chlorothiazide", "benzthiazide",
    ],
    "LOOP_DIURETIC": [
        "furosemide", "bumetanide", "torsemide", "ethacrynic acid",
    ],
    "MACROLIDE": [
        "azithromycin", "clarithromycin", "erythromycin", "telithromycin",
    ],
    "QUINOLONE": [
        "ciprofloxacin", "levofloxacin", "moxifloxacin", "norfloxacin",
        "ofloxacin", "delafloxacin",
    ],
    "TCA": [
        "amitriptyline", "nortriptyline", "imipramine", "doxepin",
        "clomipramine", "desipramine", "trimipramine", "protriptyline",
    ],
    "ANTIFUNGAL_AZOLE": [
        "fluconazole", "itraconazole", "voriconazole", "ketoconazole",
        "posaconazole", "isavuconazole",
    ],
    "SULFONYLUREA": [
        "glipizide", "glimepiride", "glyburide", "chlorpropamide",
        "tolbutamide", "tolazamide", "acetohexamide",
    ],
    "INSULIN": [
        "insulin", "insulin glargine", "insulin detemir", "insulin lispro",
        "insulin aspart", "insulin nph", "insulin regular", "insulin degludec",
        "insulin glulisine",
    ],
    "BETA_BLOCKER": [
        "metoprolol", "carvedilol", "atenolol", "propranolol", "bisoprolol",
        "labetalol", "nadolol", "pindolol", "acebutolol", "nebivolol",
        "timolol", "esmolol",
    ],
    "CALCIUM_CHANNEL_BLOCKER": [
        "amlodipine", "diltiazem", "verapamil", "nifedipine", "felodipine",
        "isradipine", "nicardipine", "nimodipine", "clevidipine",
    ],
    "PROTON_PUMP_INHIBITOR": [
        "omeprazole", "pantoprazole", "esomeprazole", "lansoprazole",
        "rabeprazole", "dexlansoprazole",
    ],
    "HIGH_ALERT_ANTIBIOTIC": [
        "vancomycin", "gentamicin", "tobramycin", "amikacin",
    ],
}

# Reverse lookup: drug name → list of classes it belongs to
_DRUG_TO_CLASSES: dict[str, list[str]] = {}
for _cls, _drugs in DRUG_CLASSES.items():
    for _drug in _drugs:
        _DRUG_TO_CLASSES.setdefault(_drug.lower(), []).append(_cls)


def get_classes(drug_name: str) -> list[str]:
    """Return all drug classes that match the given drug name."""
    return _DRUG_TO_CLASSES.get(drug_name.lower().strip(), [])


# ---------------------------------------------------------------------------
# Class-Level Interactions (severity, mechanism, clinical note)
# ---------------------------------------------------------------------------
# Format: (class_A, class_B, severity, mechanism)
# Severity: CRITICAL | MAJOR | MODERATE | MINOR
# Bidirectional — stored once, checked in both orders.

CLASS_INTERACTIONS: list[tuple[str, str, str, str]] = [
    # ---- Bleeding / Coagulation ----
    ("ANTICOAGULANT", "NSAID", "CRITICAL",
     "NSAIDs inhibit platelet function and damage GI mucosa, dramatically increasing hemorrhage risk in anticoagulated patients. "
     "FDA Black Box Warning. Associated with 13x increased risk of major GI bleed."),
    ("ANTICOAGULANT", "ANTIPLATELET", "MAJOR",
     "Dual-therapy (anticoagulant + antiplatelet) increases major bleeding 2–3x; triple therapy 4x. "
     "Use only when benefit clearly outweighs risk (e.g., recent ACS + AFib)."),
    ("ANTIPLATELET", "NSAID", "MAJOR",
     "Additive antiplatelet effect plus GI mucosal injury; significantly increased bleeding risk."),
    ("CORTICOSTEROID", "NSAID", "MAJOR",
     "Additive GI toxicity — 15x increased risk of GI bleeding and peptic ulceration. "
     "If combination required, add PPI prophylaxis."),
    # ---- CNS / Respiratory Depression ----
    ("OPIOID", "BENZODIAZEPINE", "CRITICAL",
     "Additive CNS and respiratory depression. FDA Black Box Warning (2016). "
     "Risk of fatal overdose increases 3.86x. Avoid unless no alternative; use lowest doses/shortest duration."),
    ("OPIOID", "CORTICOSTEROID", "MINOR",
     "Additive CNS sedation; monitor respiratory status."),
    # ---- Serotonin Syndrome ----
    ("SSRI", "MAOI", "CRITICAL",
     "Life-threatening serotonin syndrome. Requires 14-day washout (5 weeks for fluoxetine). "
     "Features: hyperthermia, clonus, agitation, cardiovascular instability, seizures."),
    ("SNRI", "MAOI", "CRITICAL",
     "Life-threatening serotonin syndrome — identical risk to SSRI + MAOI. Never co-administer."),
    ("SSRI", "TCA", "MAJOR",
     "SSRIs inhibit CYP2D6, raising TCA plasma levels by 2–10x. Risk of serotonin syndrome + TCA toxicity "
     "(arrhythmia, anticholinergic effects, seizures). Monitor TCA levels."),
    ("SNRI", "TCA", "MAJOR",
     "Serotonin syndrome risk + CYP2D6 inhibition raising TCA levels. Monitor closely."),
    # ---- Myopathy / Rhabdomyolysis ----
    ("STATIN", "FIBRATE", "MAJOR",
     "Increased risk of myopathy and rhabdomyolysis. Gemfibrozil specifically contraindicated with most statins "
     "(inhibits OATP1B1 transporter, raising statin exposure). Fenofibrate is preferred if combination needed."),
    ("STATIN", "ANTIFUNGAL_AZOLE", "MAJOR",
     "CYP3A4 inhibition by azoles markedly increases statin exposure (up to 20x for simvastatin). "
     "Risk of myopathy and rhabdomyolysis. Consider pravastatin/rosuvastatin (less CYP3A4 dependent)."),
    ("STATIN", "MACROLIDE", "MODERATE",
     "Clarithromycin and erythromycin are strong CYP3A4 inhibitors, raising levels of CYP3A4-metabolized statins. "
     "Azithromycin lower risk. Hold statin or switch to non-CYP3A4 statin during macrolide course."),
    # ---- Electrolyte / Renal ----
    ("ACE_INHIBITOR", "POTASSIUM_SUPPLEMENT", "MAJOR",
     "ACE inhibitors reduce aldosterone production, causing potassium retention. "
     "Supplementation significantly increases hyperkalemia risk. Monitor serum potassium closely."),
    ("ACE_INHIBITOR", "POTASSIUM_SPARING_DIURETIC", "MAJOR",
     "Both agents retain potassium via different mechanisms; life-threatening hyperkalemia can develop rapidly. "
     "Monitor potassium and renal function weekly for first month."),
    ("ACE_INHIBITOR", "ARB", "MODERATE",
     "Dual RAAS blockade — increased hyperkalemia, hypotension, and acute kidney injury risk. "
     "ONTARGET trial showed no cardiovascular benefit but increased harm. Generally avoid."),
    ("ARB", "POTASSIUM_SUPPLEMENT", "MAJOR",
     "ARBs reduce aldosterone via AT1-receptor blockade; supplementation raises hyperkalemia risk."),
    ("ARB", "POTASSIUM_SPARING_DIURETIC", "MAJOR",
     "Additive potassium retention — high risk of hyperkalemia. Close monitoring required."),
    # ---- Cardiac Arrhythmia ----
    ("QT_PROLONGING", "QT_PROLONGING", "MAJOR",
     "Additive QT prolongation increases torsades de pointes risk. Risk is synergistic, not merely additive. "
     "ECG monitoring required; avoid when QTc > 500ms."),
    ("MACROLIDE", "QT_PROLONGING", "MAJOR",
     "Macrolides independently prolong QT AND may inhibit CYP3A4, raising levels of QT-prolonging drugs. "
     "Additive torsades risk; prefer azithromycin with non-QT drugs or switch antibiotic class."),
    ("QUINOLONE", "QT_PROLONGING", "MAJOR",
     "Quinolones independently prolong QT; additive risk. Moxifloxacin has highest QT effect. "
     "ECG monitoring required."),
    ("ANTIFUNGAL_AZOLE", "QT_PROLONGING", "MAJOR",
     "Azoles prolong QT AND inhibit CYP3A4, raising QT-prolonging drug levels. Double risk pathway."),
    # ---- Glycemic Control ----
    ("CORTICOSTEROID", "SULFONYLUREA", "MODERATE",
     "Corticosteroids cause dose-dependent hyperglycemia, antagonizing oral hypoglycemic effect. "
     "Monitor blood glucose 4x/day; dose adjustment or insulin typically required."),
    ("CORTICOSTEROID", "INSULIN", "MODERATE",
     "Corticosteroids elevate blood glucose, requiring significant insulin dose increases (often 50–100% more). "
     "Post-peak glucose pattern typical; adjust basal and prandial insulin accordingly."),
    ("NSAID", "SULFONYLUREA", "MODERATE",
     "NSAIDs potentiate sulfonylurea effect by displacing from plasma proteins and inhibiting renal excretion. "
     "Risk of hypoglycemia; monitor blood glucose."),
    # ---- Renal Toxicity ----
    ("METFORMIN", "LOOP_DIURETIC", "MODERATE",
     "Loop diuretics may impair renal function, reducing metformin clearance and increasing lactic acidosis risk. "
     "Monitor renal function; hold metformin if eGFR < 30."),
    ("HIGH_ALERT_ANTIBIOTIC", "LOOP_DIURETIC", "MAJOR",
     "Additive ototoxicity and nephrotoxicity with aminoglycosides + loop diuretics. "
     "Monitor renal function, drug levels, and audiology if prolonged."),
    # ---- Lithium Toxicity ----
    ("LITHIUM", "NSAID", "MAJOR",
     "NSAIDs inhibit prostaglandin-mediated renal blood flow; lithium clearance drops 25–60%. "
     "Lithium toxicity can develop within days. Monitor lithium levels immediately after NSAID initiation."),
    ("LITHIUM", "THIAZIDE_DIURETIC", "MAJOR",
     "Thiazide-induced sodium loss triggers compensatory renal lithium retention, raising levels significantly. "
     "Monitor lithium levels within 1 week of starting or stopping thiazide."),
    ("LITHIUM", "LOOP_DIURETIC", "MODERATE",
     "Loop diuretics can raise lithium levels, though less than thiazides. Monitor lithium levels."),
    ("LITHIUM", "ACE_INHIBITOR", "MAJOR",
     "ACE inhibitors reduce renal lithium clearance; lithium toxicity reported. "
     "Monitor lithium levels closely when initiating, changing dose, or stopping ACE inhibitor."),
    # ---- Immunosuppressant Toxicity ----
    ("IMMUNOSUPPRESSANT", "NSAID", "MAJOR",
     "NSAIDs reduce renal elimination of methotrexate, raising levels by 2–3x. "
     "Risk of bone marrow suppression, hepatotoxicity, and renal failure. Contraindicated with high-dose MTX."),
    ("IMMUNOSUPPRESSANT", "ANTIFUNGAL_AZOLE", "MAJOR",
     "Azoles inhibit CYP3A4/P-glycoprotein, raising cyclosporine/tacrolimus levels dramatically. "
     "Reduce immunosuppressant dose and monitor trough levels daily."),
    # ---- Beta-Blocker Specific ----
    ("BETA_BLOCKER", "CALCIUM_CHANNEL_BLOCKER", "MODERATE",
     "Verapamil and diltiazem (non-dihydropyridine CCBs) + beta-blockers: additive negative chronotropy and inotropy. "
     "Risk of bradycardia, AV block, and heart failure. Avoid combination; if necessary, monitor closely."),
    # ---- Digoxin Toxicity ----
    ("DIGOXIN", "ANTIARRHYTHMIC", "MAJOR",
     "Amiodarone, dronedarone, and quinidine significantly increase digoxin levels (amiodarone: 70–100%). "
     "Reduce digoxin dose by 30–50% when adding antiarrhythmic; monitor digoxin levels and ECG."),
    ("DIGOXIN", "MACROLIDE", "MODERATE",
     "Macrolides may increase digoxin absorption and inhibit P-glycoprotein efflux, raising digoxin levels. "
     "Monitor digoxin levels during and after macrolide course."),
    # ---- PPI / Antiplatelet ----
    ("PROTON_PUMP_INHIBITOR", "ANTIPLATELET", "MODERATE",
     "Omeprazole and esomeprazole inhibit CYP2C19, reducing clopidogrel activation (active metabolite ↓47%). "
     "Increased thrombosis risk in patients on clopidogrel. Use pantoprazole or rabeprazole instead."),
]


# ---------------------------------------------------------------------------
# Individual Drug-Drug Interactions (specific drug pairs)
# ---------------------------------------------------------------------------
# Keys: tuple of two lowercase generic drug names (sorted alphabetically)
# Value: (severity, clinical_note)

def _pair(*drugs: str) -> tuple[str, str]:
    """Create a canonical sorted drug-pair key."""
    return tuple(sorted(d.lower() for d in drugs))  # type: ignore[return-value]


INDIVIDUAL_INTERACTIONS: dict[tuple[str, str], tuple[str, str]] = {
    _pair("warfarin", "aspirin"): ("CRITICAL",
        "Aspirin irreversibly inhibits COX-1 (antiplatelet) AND displaces warfarin from albumin. "
        "Combination increases major bleeding risk dramatically. Use only when both indications are strong (e.g., AFib + ACS); "
        "prefer enteric-coated 81mg if required."),
    _pair("warfarin", "fluconazole"): ("MAJOR",
        "Fluconazole is a potent CYP2C9 inhibitor — warfarin's primary metabolic route. "
        "INR can double within 1–2 days. Reduce warfarin dose and monitor INR every 48h during fluconazole course."),
    _pair("warfarin", "amiodarone"): ("CRITICAL",
        "Amiodarone inhibits CYP2C9 AND CYP3A4; warfarin levels rise significantly and effect persists "
        "weeks after amiodarone is stopped (half-life 40–55 days). Reduce warfarin dose by 30–50%, monitor INR weekly."),
    _pair("warfarin", "naproxen"): ("CRITICAL",
        "Naproxen inhibits COX-1 (antiplatelet), damages GI mucosa, AND displaces warfarin from protein binding. "
        "Three-mechanism major bleeding risk. Avoid; use acetaminophen for analgesia."),
    _pair("simvastatin", "amiodarone"): ("MAJOR",
        "Amiodarone inhibits CYP3A4, increasing simvastatin exposure >3x. "
        "FDA limit: simvastatin dose capped at 20mg when combined with amiodarone. "
        "Consider switching to rosuvastatin or pravastatin."),
    _pair("digoxin", "amiodarone"): ("CRITICAL",
        "Amiodarone inhibits P-glycoprotein and reduces renal/non-renal digoxin clearance. "
        "Digoxin levels rise 70–100% within 2 weeks. Reduce digoxin dose by 50% when starting amiodarone; "
        "monitor levels and ECG."),
    _pair("metformin", "iv contrast"): ("MAJOR",
        "IV contrast media can precipitate contrast-induced nephropathy; metformin accumulates with impaired renal function "
        "causing lactic acidosis (fatality rate ~50%). Hold metformin 48h before elective contrast; "
        "do not restart until renal function confirmed normal."),
    _pair("methotrexate", "ibuprofen"): ("CRITICAL",
        "Ibuprofen reduces renal tubular secretion of methotrexate AND decreases renal blood flow. "
        "MTX levels can rise 3–4x; risk of life-threatening bone marrow suppression, hepatotoxicity, mucositis."),
    _pair("methotrexate", "naproxen"): ("CRITICAL",
        "Same mechanism as MTX + ibuprofen. Avoid all NSAIDs with methotrexate unless renal function is excellent "
        "and dose is very low (<10mg/week) with weekly CBC monitoring."),
    _pair("clopidogrel", "omeprazole"): ("MODERATE",
        "Omeprazole inhibits CYP2C19 by 47%, reducing conversion of clopidogrel to its active thiol metabolite. "
        "Associated with increased MACE in observational studies. Switch to pantoprazole or rabeprazole."),
    _pair("tramadol", "sertraline"): ("MAJOR",
        "Tramadol has weak SNRI activity + opioid effects. Combined with SSRI/SNRI: serotonin syndrome risk. "
        "Additionally, both lower seizure threshold. Use alternative opioid analgesic."),
    _pair("tramadol", "fluoxetine"): ("MAJOR",
        "Fluoxetine inhibits CYP2D6 (tramadol activation) + serotonin syndrome risk + seizure lowering. "
        "Avoid combination; use alternative opioid."),
    _pair("spironolactone", "lisinopril"): ("MAJOR",
        "Both agents retain potassium via different mechanisms. Major hyperkalemia risk. "
        "However, combination is guideline-recommended in heart failure at HFrEF — if used, start low, monitor K+ weekly "
        "for 1 month then monthly; hold if K+ > 5.5 mEq/L or SCr > 2.5 mg/dL."),
    _pair("furosemide", "gentamicin"): ("MAJOR",
        "Additive ototoxicity (both damage cochlear hair cells) and nephrotoxicity. "
        "Monitor aminoglycoside levels (peak/trough), renal function, and audiometry if prolonged course."),
    _pair("vancomycin", "furosemide"): ("MODERATE",
        "Additive nephrotoxicity; furosemide can increase vancomycin trough levels by reducing renal clearance. "
        "Monitor vancomycin AUC/MIC and renal function closely."),
    _pair("cyclosporine", "fluconazole"): ("MAJOR",
        "Fluconazole is a potent CYP3A4/P-gp inhibitor; cyclosporine levels can rise 2–3x within 24–48h. "
        "Nephrotoxicity, neurotoxicity risk. Monitor cyclosporine trough daily; reduce dose preemptively."),
    _pair("tacrolimus", "fluconazole"): ("MAJOR",
        "Same mechanism as cyclosporine + fluconazole. Tacrolimus levels can triple. "
        "Reduce tacrolimus dose by 50% and monitor daily troughs."),
    _pair("lithium", "hydrochlorothiazide"): ("MAJOR",
        "Thiazide-induced sodium loss triggers compensatory sodium and lithium reabsorption in proximal tubule. "
        "Lithium levels rise 25–50% within days. Monitor lithium levels within 1 week."),
    _pair("warfarin", "clarithromycin"): ("MAJOR",
        "Clarithromycin inhibits CYP3A4 AND may alter gut flora, reducing vitamin K production. "
        "INR can rise significantly within days. Monitor INR every 2–3 days during clarithromycin course."),
    _pair("atorvastatin", "clarithromycin"): ("MAJOR",
        "Clarithromycin strongly inhibits CYP3A4; atorvastatin AUC increases ~56%. "
        "Risk of myopathy. Temporarily reduce atorvastatin dose or use pravastatin during clarithromycin course."),
    _pair("metoprolol", "diltiazem"): ("MODERATE",
        "Additive negative chronotropy and AV node conduction slowing. Risk of bradycardia and high-degree AV block. "
        "Monitor heart rate and rhythm; ECG if symptomatic."),
    _pair("metoprolol", "verapamil"): ("MAJOR",
        "Verapamil (non-DHP CCB) + beta-blocker: profound additive cardiac depression. "
        "Risk of complete heart block and cardiogenic shock. Generally contraindicated IV; oral requires close monitoring."),
    _pair("sotalol", "ondansetron"): ("MAJOR",
        "Both independently prolong QT; additive torsades de pointes risk. "
        "If antiemetic required in sotalol patient, prefer metoclopramide or prochlorperazine."),
    _pair("haloperidol", "ondansetron"): ("MAJOR",
        "Additive QT prolongation; both independently cause torsades. ECG monitoring required. "
        "Consider alternative antiemetic (metoclopramide) or antipsychotic."),
    _pair("warfarin", "metronidazole"): ("MAJOR",
        "Metronidazole inhibits CYP2C9 (major warfarin metabolizer) + CYP3A4. "
        "INR typically doubles within 3–5 days. Reduce warfarin dose by 25–50%; monitor INR every 2 days."),
    _pair("phenytoin", "fluconazole"): ("MAJOR",
        "Fluconazole inhibits CYP2C9; phenytoin levels rise significantly with risk of toxicity (nystagmus, ataxia, encephalopathy). "
        "Monitor phenytoin levels closely."),
    _pair("warfarin", "aspirin"): ("CRITICAL",
        "Aspirin inhibits platelet COX-1 (antiplatelet) AND displaces warfarin from albumin (pharmacokinetic). "
        "Highest bleeding risk combination in outpatient setting. Use only if dual indication documented and risk/benefit reviewed."),
}


# ---------------------------------------------------------------------------
# Common Medication Name Normalizer (brand → generic)
# ---------------------------------------------------------------------------

BRAND_TO_GENERIC: dict[str, str] = {
    # Anticoagulants
    "coumadin": "warfarin", "jantoven": "warfarin",
    "eliquis": "apixaban", "xarelto": "rivaroxaban",
    "pradaxa": "dabigatran", "savaysa": "edoxaban", "arixtra": "fondaparinux",
    "lovenox": "enoxaparin", "fragmin": "dalteparin",
    # Statins
    "lipitor": "atorvastatin", "zocor": "simvastatin", "crestor": "rosuvastatin",
    "pravachol": "pravastatin", "mevacor": "lovastatin", "lescol": "fluvastatin",
    "livalo": "pitavastatin",
    # Antihypertensives
    "cozaar": "losartan", "diovan": "valsartan", "avapro": "irbesartan",
    "benicar": "olmesartan", "atacand": "candesartan", "micardis": "telmisartan",
    "prinivil": "lisinopril", "zestril": "lisinopril", "vasotec": "enalapril",
    "altace": "ramipril", "capoten": "captopril", "lotensin": "benazepril",
    "accupril": "quinapril",
    # Beta-blockers
    "toprol": "metoprolol", "toprol-xl": "metoprolol", "lopressor": "metoprolol",
    "coreg": "carvedilol", "tenormin": "atenolol", "inderal": "propranolol",
    "zebeta": "bisoprolol", "trandate": "labetalol", "bystolic": "nebivolol",
    # CCBs
    "norvasc": "amlodipine", "cardizem": "diltiazem", "calan": "verapamil",
    "procardia": "nifedipine", "plendil": "felodipine",
    # Opioids
    "oxycontin": "oxycodone", "percocet": "oxycodone", "vicodin": "hydrocodone",
    "dilaudid": "hydromorphone", "duragesic": "fentanyl", "ultram": "tramadol",
    "suboxone": "buprenorphine", "dolophine": "methadone",
    # Benzodiazepines
    "valium": "diazepam", "ativan": "lorazepam", "xanax": "alprazolam",
    "klonopin": "clonazepam", "versed": "midazolam", "restoril": "temazepam",
    # Antiplatelets
    "plavix": "clopidogrel", "brilinta": "ticagrelor", "effient": "prasugrel",
    "aggrenox": "dipyridamole",
    # Antibiotics
    "zithromax": "azithromycin", "biaxin": "clarithromycin", "ery-tab": "erythromycin",
    "cipro": "ciprofloxacin", "levaquin": "levofloxacin", "avelox": "moxifloxacin",
    "diflucan": "fluconazole", "sporanox": "itraconazole", "vfend": "voriconazole",
    "nizoral": "ketoconazole",
    # Antidepressants
    "prozac": "fluoxetine", "zoloft": "sertraline", "paxil": "paroxetine",
    "celexa": "citalopram", "lexapro": "escitalopram", "luvox": "fluvoxamine",
    "effexor": "venlafaxine", "cymbalta": "duloxetine",
    # Antipsychotics
    "haldol": "haloperidol", "seroquel": "quetiapine", "abilify": "aripiprazole",
    "risperdal": "risperidone", "zyprexa": "olanzapine",
    # Antiarrhythmics
    "pacerone": "amiodarone", "cordarone": "amiodarone", "multaq": "dronedarone",
    "betapace": "sotalol",
    # Cardiac glycosides
    "lanoxin": "digoxin",
    # Diuretics
    "lasix": "furosemide", "bumex": "bumetanide", "demadex": "torsemide",
    "microzide": "hydrochlorothiazide", "hctz": "hydrochlorothiazide",
    "aldactone": "spironolactone", "inspra": "eplerenone",
    # NSAIDs
    "advil": "ibuprofen", "motrin": "ibuprofen", "aleve": "naproxen",
    "naprosyn": "naproxen", "toradol": "ketorolac", "celebrex": "celecoxib",
    "voltaren": "diclofenac", "mobic": "meloxicam",
    # Diabetes
    "glucophage": "metformin", "fortamet": "metformin", "glumetza": "metformin",
    "glucotrol": "glipizide", "amaryl": "glimepiride", "diabeta": "glyburide",
    "micronase": "glyburide", "lantus": "insulin glargine", "basaglar": "insulin glargine",
    "levemir": "insulin detemir", "humalog": "insulin lispro", "novolog": "insulin aspart",
    "nph": "insulin nph",
    # Other
    "lithobid": "lithium", "eskalith": "lithium",
    "prilosec": "omeprazole", "nexium": "esomeprazole", "prevacid": "lansoprazole",
    "protonix": "pantoprazole", "aciphex": "rabeprazole",
    "zofran": "ondansetron",
    "klor-con": "potassium chloride", "k-dur": "potassium chloride", "micro-k": "potassium chloride",
}


def normalize_drug_name(name: str) -> str:
    """Convert brand names to generic; lowercase and strip."""
    cleaned = name.lower().strip()
    return BRAND_TO_GENERIC.get(cleaned, cleaned)


# ---------------------------------------------------------------------------
# High-Alert Medication List (require extra reconciliation care)
# ---------------------------------------------------------------------------

HIGH_ALERT_MEDS: set[str] = {
    "warfarin", "heparin", "enoxaparin", "rivaroxaban", "apixaban", "dabigatran",
    "insulin", "insulin glargine", "insulin detemir", "insulin lispro", "insulin aspart",
    "methotrexate", "lithium", "digoxin", "amiodarone", "sotalol",
    "phenytoin", "carbamazepine", "valproate", "cyclosporine", "tacrolimus",
    "metformin",  # hold before contrast / surgery
    "oxycodone", "hydrocodone", "hydromorphone", "fentanyl", "morphine", "methadone",
    "clonidine",  # rebound hypertension if abruptly stopped
    "corticosteroids",  # adrenal insufficiency if abruptly stopped
    "phenobarbital",
    "potassium chloride",  # IV form high-alert
}


def is_high_alert(drug_name: str) -> bool:
    """Return True if the normalized drug name is a high-alert medication."""
    normalized = normalize_drug_name(drug_name)
    return normalized in HIGH_ALERT_MEDS or any(
        normalized.startswith(ha) for ha in HIGH_ALERT_MEDS
    )


# ---------------------------------------------------------------------------
# Public API: Check interactions between two drugs
# ---------------------------------------------------------------------------

def check_pair_interaction(
    drug_a: str, drug_b: str
) -> Optional[tuple[str, str, str]]:
    """
    Check for a known interaction between two drugs.

    Returns: (severity, source, description) or None if no interaction found.
    source is 'individual' or 'class:{CLASS_A}+{CLASS_B}'.
    """
    a_norm = normalize_drug_name(drug_a)
    b_norm = normalize_drug_name(drug_b)

    # 1. Check individual interaction table
    pair_key = _pair(a_norm, b_norm)
    if pair_key in INDIVIDUAL_INTERACTIONS:
        sev, desc = INDIVIDUAL_INTERACTIONS[pair_key]
        return (sev, "individual", desc)

    # 2. Check class-based interactions
    a_classes = set(get_classes(a_norm))
    b_classes = set(get_classes(b_norm))

    best: Optional[tuple[str, str, str]] = None
    severity_rank = {"CRITICAL": 4, "MAJOR": 3, "MODERATE": 2, "MINOR": 1}

    for cls_a, cls_b, sev, desc in CLASS_INTERACTIONS:
        if (cls_a in a_classes and cls_b in b_classes) or (
            cls_b in a_classes and cls_a in b_classes
        ):
            if best is None or severity_rank.get(sev, 0) > severity_rank.get(best[0], 0):
                source = f"class:{cls_a}+{cls_b}"
                best = (sev, source, desc)

    return best


def get_all_interactions(
    drug_list: list[str],
) -> list[dict]:
    """
    Check all pairs in a drug list for interactions.
    Returns a list of interaction dicts, sorted by severity (most severe first).
    """
    severity_rank = {"CRITICAL": 4, "MAJOR": 3, "MODERATE": 2, "MINOR": 1}
    results = []
    normed = [(d, normalize_drug_name(d)) for d in drug_list]

    for i in range(len(normed)):
        for j in range(i + 1, len(normed)):
            orig_a, norm_a = normed[i]
            orig_b, norm_b = normed[j]
            interaction = check_pair_interaction(norm_a, norm_b)
            if interaction:
                sev, source, desc = interaction
                results.append({
                    "drug_a": orig_a,
                    "drug_b": orig_b,
                    "drug_a_norm": norm_a,
                    "drug_b_norm": norm_b,
                    "severity": sev,
                    "source": source,
                    "description": desc,
                })

    results.sort(key=lambda x: severity_rank.get(x["severity"], 0), reverse=True)
    return results
