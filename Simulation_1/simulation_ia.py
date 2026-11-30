#!/usr/bin/env python3
"""Phase 4.2 bis.9 — modèle exploratoire, pas une prévision. Python >= 3.10.
Tous les flux européens sont en euros constants 2025 ; USA en dollars 2025.
Voir README.md pour les sources, hypothèses et limites. Pas de dépendance obligatoire.
"""
from __future__ import annotations
import argparse, csv, json, math, itertools
from pathlib import Path
from dataclasses import dataclass

ROOT = Path(__file__).resolve().parent
BASE_YEAR = 2025
HORIZONS = (2030, 2040, 2050)
RULES = ('nominal', 'ppa', 'median', 'hybride')

@dataclass(frozen=True)
class Country:
    code: str; name: str; currency: str; gdp: float; pop: float
    fx: float; price: float | None; median: float | None; ppp_gdp: float
    balance: float | None; debt: float | None; median_quality: str; adoption: float | None

def load_countries(path):
    def opt(s): return float(s) if s.strip() else None
    result = []
    with open(path, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            us = r['code'] == 'US'; fx=float(r['change_par_euro'])
            result.append(Country(r['code'],r['pays'],r['devise'],float(r['pib_monnaie_millions'])*1e6/(1 if us else fx),float(r['population_milliers'])*1000,fx,opt(r['prix_ue100']),opt(r['mediane_spa_annuelle']),float(r['pib_ppa_ue100']),opt(r['solde_public_pct']),opt(r['dette_pct']),r['qualite_mediane'],opt(r['adoption_ia_pct'])))
    if len({c.code for c in result}) != len(result): raise ValueError('Codes pays en double')
    if any(c.gdp<=0 or c.pop<=0 or c.fx<=0 or (c.code!='US' and (not c.price or not c.median)) for c in result): raise ValueError('Base incomplète ou invalide')
    if len(result)!=28 or 'FR' not in {c.code for c in result} or 'US' not in {c.code for c in result}: raise ValueError('27 Etats UE et USA requis')
    return result

def physical(demand_mw, p):
    """Capacité IT additionnelle: budgets résiduels APRÈS usages prioritaires.
    Eau directe fournie (m3), eau indirecte douce consommée (m3), plafonds distincts.
    Le résultat ne valide pas un projet réel (pas de bassin / saison / biodiversité locale).
    """
    if demand_mw<0 or not 0<p['u']<=1 or p['pue']<1 or any(p[k]<0 for k in ('wue','eau_indirecte_l_kwh','carbone_kg_kwh','terrain_ha_mw','ingenieurs_mw','energie_twh','eau_directe_m3','eau_indirecte_m3','carbone_t','terrain_non_agri_ha','ingenieurs','raccordement_mw','eau_mois_sec_m3','facteur_saison_seche','agriculture_indice','agriculture_plancher')): raise ValueError('Contraintes physiques invalides')
    e_it=8760*p['u']; e=e_it*p['pue'] # MWh/MW
    def limit(cap, intensity): return cap/intensity if intensity>0 else math.inf
    caps={'demande': demand_mw,'electricite':limit(p['energie_twh']*1e6,e), 'raccordement':p['raccordement_mw']/p['pue'], 'eau_directe':limit(p['eau_directe_m3'],e_it*p['wue']), 'eau_mois_sec':limit(p['eau_mois_sec_m3'],e_it*p['wue']*p['facteur_saison_seche']/12), 'eau_indirecte':limit(p['eau_indirecte_m3'],e*p['eau_indirecte_l_kwh']), 'carbone':limit(p['carbone_t'],e*p['carbone_kg_kwh']), 'terrain_non_agricole':limit(p['terrain_non_agri_ha'],p['terrain_ha_mw']), 'competences':limit(p['ingenieurs'],p['ingenieurs_mw'])}
    # Pas de nouveau site si la protection agricole ou écologique n'est pas validée.
    if not p['protection_alimentaire'] or not p['protection_ecologique'] or p['agriculture_indice']<p['agriculture_plancher']: caps['protection']=0
    mw=min(caps.values()); e_total=mw*e
    return {'mw_it_demande':demand_mw,'mw_it_autorise':mw,'contrainte':min(caps,key=caps.get),'electricite_twh':e_total/1e6,'eau_directe_m3':mw*e_it*p['wue'],'eau_mois_sec_m3':mw*e_it*p['wue']*p['facteur_saison_seche']/12,'eau_indirecte_m3':e_total*p['eau_indirecte_l_kwh'],'carbone_t':e_total*p['carbone_kg_kwh'],'terrain_ha':mw*p['terrain_ha_mw'],'cout_electricite':e_total*p['prix_mwh'],'ratio_capacite':mw/demand_mw if demand_mw else 1}

def weights(rows, rule, solidarity, ref_median):
    if rule not in RULES or not 0<=solidarity<=1 or ref_median<=0: raise ValueError('Pondération invalide')
    if rule=='nominal': return [1.0]*len(rows)
    if any(r['prix'] is None or r['mediane'] is None for r in rows): raise ValueError('PPA/revenu manquant')
    if rule=='ppa': return [r['prix'] for r in rows]
    if rule=='median': return [r['mediane']*r['prix']/ref_median for r in rows]
    return [r['prix']*(1+solidarity*max(0,1-r['mediane']/ref_median)) for r in rows]

def allocate(rows, theta, rule, solidarity=.5, ref_median=22638):
    """Section 27 sexies.15 ; préserve le budget et la somme des transferts."""
    if not 0<=theta<=1: raise ValueError('theta hors [0,1]')
    if len({r['unite'] for r in rows})!=1: raise ValueError('Ne pas mutualiser des devises différentes')
    if any(r['capacite']<0 or r['adultes']<=0 for r in rows): raise ValueError('Ressources/population invalides')
    w=weights(rows,rule,solidarity,ref_median); B=sum(r['capacite'] for r in rows); den=sum(r['adultes']*wi for r,wi in zip(rows,w)); out=[]
    for r,wi in zip(rows,w):
        c=r['capacite']; v=(1-theta)*c+theta*B*r['adultes']*wi/den; d=v/(12*r['adultes'])
        out.append({**r,'regle':rule,'theta':theta,'versement':v,'transfert_net':v-c,'dividende_mensuel_reel':d,'dividende_mensuel_nominal_local':d*r['inflation_cumulee']*r['fx_local'],'dividende_mensuel_spa':d/r['prix'] if r['prix'] else None,'couverture_100_spa':(d/r['prix']/100 if r['prix'] else None)})
    assert math.isclose(sum(r['versement'] for r in out),B,rel_tol=1e-12,abs_tol=1e-4)
    assert abs(sum(r['transfert_net'] for r in out))<=max(1e-4,B*1e-12)
    return out

def trajectory(c, s, config, regime, exit_case=None):
    """Trajectoire annuelle conditionnelle. Flux constants 2025 ; dette stylisée.
    L'effet de sortie est un écart de niveau, pas une croissance répétée.
    Les rendements du fonds sont externes au surplus taxable et réels, par hypothèse.
    """
    a={**config['commun'],**s,**config['pays'].get(c.code,{})}
    if not all(0<=a[k]<=1 for k in ('part_adultes','fraction_fiscalisable','taux_prelevement','part_epargne_fonds','part_gain_dependant_calcul','part_propriete_nationale','part_recettes_reserve')): raise ValueError('Fraction hors [0,1]')
    if not 0<=a['sensibilite_adoption']<=1: raise ValueError('Sensibilité adoption hors [0,1]')
    if not 0<=a['perte_heures_max']<1 or a['croissance_base']<=-1 or a['inflation']<=-1 or a['croissance_population']<=-1 or a['productivite_ia']<0 or a['rendement_reel_fonds']<-1: raise ValueError('Hypothèse dynamique invalide')
    if any(a[k]<0 for k in ('perte_recettes_composition','cout_transition','reserve_agri_ecologie','mw_par_milliard','prix_ref_mwh')): raise ValueError('Coûts négatifs')
    stock=0.; debt=c.gdp*c.debt/100 if c.debt is not None else None; rows=[]
    for year in range(BASE_YEAR+1,2051):
        t=year-BASE_YEAR; ramp=min(t/10,1); scale=c.gdp/2991056000000 if c.code!='US' else c.gdp/30861300000000
        baseline=c.gdp*(1+a['croissance_base'])**t; adults=c.pop*a['part_adultes']*(1+a['croissance_population'])**t
        infl=(1+a['inflation'])**t; p={**config['physique_france'],**config['physique_pays'].get(c.code,{})}
        # Pour les autres pays, plafonds synthétiques proportionnels au PIB (pas des mesures).
        if c.code!='FR':
            for k in ('energie_twh','raccordement_mw','eau_directe_m3','eau_indirecte_m3','carbone_t','terrain_non_agri_ha','ingenieurs','eau_mois_sec_m3'): p[k]*=scale
        for k,v in s.get('physique',{}).items(): p[k]=v
        if exit_case: p['prix_mwh']+=exit_case['delta_prix_electricite']*ramp
        dc=physical(a['mw_par_milliard']*c.gdp/1e9*t/25,p)
        # Une sensibilité arbitraire au taux d'adoption initial, qui s'efface à 2050.
        adoption_factor=1+a['sensibilite_adoption']*((c.adoption/20-1) if c.adoption is not None else 0)*max(0,1-t/25)
        q=(1+a['productivite_ia'])**t-1
        q*=adoption_factor
        q*=1-a['part_gain_dependant_calcul']*(1-dc['ratio_capacite'])
        loss=a['perte_heures_max']*ramp; gain=(1+q)*(1-loss)-1
        # Perte d'heures = non réabsorbées ; pas un taux de chômage mesuré.
        surplus=baseline*gain
        # Ecart de coût électrique seulement: prix de référence déjà inclus dans le gain.
        # Pour US, prix et coûts locaux en dollars par convention, jamais agrégés avec UE.
        diff_energy=dc['electricite_twh']*1e6*(p['prix_mwh']-a['prix_ref_mwh'])
        surplus-=diff_energy
        # k = base fiscale marginale; propriété étrangère réduit la fraction capturable
        # selon une hypothèse explicite, non une règle de droit fiscal.
        taxable=surplus*a['fraction_fiscalisable']*a['part_propriete_nationale']
        fiscal=taxable*a['taux_prelevement']; L=baseline*loss*a['perte_recettes_composition']; T=baseline*loss*a['cout_transition']; Q=baseline*a['reserve_agri_ecologie']*ramp
        # Solde institutionnel séparé, uniquement France hors UE. Pas de rupture automatique.
        inst=0.; gdp_delta=0.; detail={k:0. for k in ('economies_ue','transition_ue','interets_ue','transit','energie_fiscale','agriculture','defense','effet_pib_fiscal')}
        if exit_case:
            # L'effet PIB agrège commerce et continuité industrielle, sans double comptage.
            gdp_delta=baseline*(exit_case['ecart_pib_autres']-exit_case['part_pib_cooperation']*(1-exit_case['continuite_industrielle']))*ramp
            for k in detail:
                if k!='effet_pib_fiscal': detail[k]=exit_case[k]*1e9*ramp
            detail['effet_pib_fiscal']=gdp_delta*exit_case['taux_recettes_marginal']
            inst=detail['economies_ue']-detail['transition_ue']-detail['interets_ue']+detail['transit']+detail['energie_fiscale']-detail['agriculture']+detail['defense']+detail['effet_pib_fiscal']
        output=max(1.,baseline+surplus+gdp_delta)
        fund_return=stock*a['rendement_reel_fonds']; H=max(0.,fund_return); stock+=min(0.,fund_return)
        net=fiscal+H-L-T-Q+inst
        # Réserver une part des ressources positives et financer un fonds sans emprunter.
        available=max(0.,net); reserve=available*a['part_recettes_reserve']; deposit=(available-reserve)*a['part_epargne_fonds']; stock+=deposit; capacity=available-reserve-deposit
        gap=max(0.,-net)
        # Convention: déficit de référence persistant en % du PIB contrefactuel,
        # dette en monnaie constante; réévaluation réelle à inflation constante.
        if debt is not None:
            debt=max(0.,debt/(1+a['inflation'])-baseline*c.balance/100+gap-reserve)
        rows.append({'pays':c.name,'code':c.code,'regime':regime,'scenario':s['nom'],'annee':year,'unite':'USD_2025' if c.code=='US' else 'EUR_2025','adultes':adults,'pib_reference':baseline,'pib_simule':output,'pib_ppa_ue100_2025':c.ppp_gdp,'prix':c.price/100 if c.price else None,'mediane':c.median,'qualite_mediane':c.median_quality,'inflation_cumulee':infl,'fx_local':1 if c.code=='US' else c.fx,'adoption_ia_2025_pct':c.adoption,'facteur_adoption':adoption_factor,'gain_productivite':q,'perte_heures':loss,'surplus_ia':surplus,'recettes_ia':fiscal,'pertes_recettes':L,'transition':T,'provision_agri_ecologie':Q,'rendement_fonds':H,'solde_institutionnel':inst,'ecart_pib_institutionnel':gdp_delta,'ressource_nette':net,'manque_financement':gap,'reserve_budget':reserve,'versement_fonds':deposit,'stock_fonds':stock,'capacite':capacity,'dette_pct_simulee':100*debt/output if debt is not None else None,**detail,**dc})
    return rows

def write_csv(path, rows):
    if not rows: return
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def run(countries, config):
    eu=[c for c in countries if c.code!='US']; fr=next(c for c in eu if c.code=='FR'); us=next(c for c in countries if c.code=='US'); out=[]; dynamics=[]
    for s in config['scenarios']:
        paths={c.code:trajectory(c,s,config,'UE') for c in eu}; usa=trajectory(us,s,config,'USA'); exits={x['nom']:trajectory(fr,s,config,'FR_hors_UE_'+x['nom'],x) for x in config['sortie_france']}
        dynamics.extend(itertools.chain.from_iterable(paths.values())); dynamics.extend(usa); dynamics.extend(itertools.chain.from_iterable(exits.values()))
        for year in HORIZONS:
            ix=year-BASE_YEAR-1; rows=[paths[c.code][ix] for c in eu]; # Same national capacity across distribution rules.
            for theta,rule in itertools.product(config['mutualisations'],RULES):
                out.extend(allocate(rows,theta,rule,config['solidarite'],config['mediane_ref_spa']))
            out.extend(allocate([usa[ix]],0,'nominal'))
            for path in exits.values(): out.extend(allocate([path[ix]],0,'nominal'))
    return out,dynamics

def sensitivity(countries, config):
    fr=next(c for c in countries if c.code=='FR'); s=next(s for s in config['scenarios'] if s['nom']=='central'); result=[]
    for g,tau,wue,cap in itertools.product((.002,.005,.009),(.15,.25,.35),(.05,.3,1.5),(200000,1000000)):
        # Copie indépendante: seul le scénario choisi change.
        cfg=json.loads(json.dumps(config)); cfg['commun']['taux_prelevement']=tau; cfg['pays'].setdefault('FR',{})['taux_prelevement']=tau; cfg['physique_france']['wue']=wue; cfg['physique_france']['eau_directe_m3']=cap; cfg['physique_france']['eau_mois_sec_m3']=cap/8
        ss={**s,'productivite_ia':g}; r=trajectory(fr,ss,cfg,'FR_sensibilite')[14]; x=allocate([r],0,'nominal')[0]; result.append({'productivite_ia_annuelle':g,'taux_prelevement':tau,'wue':wue,'plafond_eau_m3':cap,'dividende_eur_2025':x['dividende_mensuel_reel'],'capacite_mw':x['mw_it_autorise'],'contrainte':x['contrainte'],'eau_m3':x['eau_directe_m3']})
    return result

def summarize(rows):
    result=[]
    for key, group in itertools.groupby(sorted(rows,key=lambda r:(r['regime'],r['scenario'],r['annee'],r['theta'],r['regle'])),key=lambda r:(r['regime'],r['scenario'],r['annee'],r['theta'],r['regle'])):
        rr=list(group); total=sum(r['versement'] for r in rr); n=sum(r['adultes'] for r in rr); gdp=sum(r['pib_simule'] for r in rr); f=next((r for r in rr if r['code']=='FR'),None)
        result.append(dict(zip(('regime','scenario','annee','theta','regle'),key))|{'unite':rr[0]['unite'],'adultes':n,'budget_milliards':total/1e9,'budget_pct_pib':100*total/gdp,'dividende_moyen':total/(12*n),'fr_dividende':f['dividende_mensuel_reel'] if f else None,'fr_transfert_milliards':f['transfert_net']/1e9 if f else None,'fr_mw_it':f['mw_it_autorise'] if f else None,'fr_eau_m3':f['eau_directe_m3'] if f else None})
    return result

def plot(summary,out):
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print('Matplotlib absent : CSV générés, graphiques ignorés.'); return
    fig,ax=plt.subplots(figsize=(8,4.5))
    for s in ('prudent','central','haut'):
        rr=[r for r in summary if r['regime']=='UE' and r['scenario']==s and r['theta']==1 and r['regle']=='ppa']; ax.plot([r['annee'] for r in rr],[r['fr_dividende'] for r in rr],marker='o',label=s)
    ax.set(title='France : dividende avec mutualisation UE intégrale (PPA)',ylabel='EUR constants 2025 / mois',xlabel='Année'); ax.legend(); fig.tight_layout(); fig.savefig(out/'dividende_france.png',dpi=150); plt.close(fig)

def main():
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--data',type=Path,default=ROOT/'base_2025.csv'); parser.add_argument('--config',type=Path,default=ROOT/'hypotheses.json'); parser.add_argument('--out',type=Path,default=ROOT/'resultats'); parser.add_argument('--plots',action='store_true'); args=parser.parse_args()
    countries=load_countries(args.data); config=json.loads(args.config.read_text(encoding='utf-8')); args.out.mkdir(parents=True,exist_ok=True)
    rows,dyn=run(countries,config); summary=summarize(rows); sens=sensitivity(countries,config); write_csv(args.out/'pays.csv',rows); write_csv(args.out/'trajectoires_annuelles.csv',dyn); write_csv(args.out/'synthese.csv',summary); write_csv(args.out/'sensibilite_france_2040.csv',sens)
    if args.plots: plot(summary,args.out)
    print(f'{len(rows)} lignes de redistribution, {len(dyn)} trajectoires pays-années, {len(sens)} tests de sensibilité. Résultats : {args.out}')

if __name__=='__main__': main()
