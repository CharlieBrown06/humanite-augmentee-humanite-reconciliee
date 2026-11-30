import unittest, json, math
from simulation_ia import *

class TestSimulation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=load_countries(ROOT/'base_2025.csv')
        cls.cfg=json.loads((ROOT/'hypotheses.json').read_text())
        cls.rows,cls.dyn=run(cls.c,cls.cfg)
    def test_population_and_gdp(self):
        self.assertEqual(len(self.c),28)
        self.assertAlmostEqual(sum(c.gdp for c in self.c if c.code!='US')/1e9,18884.567,delta=.1)
    def test_physical(self):
        p={**self.cfg['physique_france'],'wue':.3}; r=physical(100,p)
        self.assertAlmostEqual(r['electricite_twh'],.84096)
        self.assertAlmostEqual(r['eau_directe_m3'],210240)
        for k in ('protection_alimentaire','protection_ecologique'):
            self.assertEqual(physical(100,{**p,k:False})['mw_it_autorise'],0)
        self.assertEqual(physical(100,{**p,'agriculture_indice':.99})['mw_it_autorise'],0)
        self.assertEqual(physical(100,{**p,'eau_directe_m3':0})['mw_it_autorise'],0)
        self.assertEqual(physical(100,{**p,'eau_mois_sec_m3':0})['mw_it_autorise'],0)
    def test_conservation(self):
        for _, group in itertools.groupby(sorted(self.rows,key=lambda r:(r['regime'],r['scenario'],r['annee'],r['theta'],r['regle'])),key=lambda r:(r['regime'],r['scenario'],r['annee'],r['theta'],r['regle'])):
            rr=list(group); self.assertAlmostEqual(sum(r['versement']-r['capacite'] for r in rr)/1e9,0,places=8)
            self.assertTrue(all(r['versement']>=0 for r in rr))
            if rr[0]['theta']==0:self.assertTrue(all(abs(r['transfert_net'])<1e-4 for r in rr))
            if rr[0]['theta']==1 and rr[0]['regle']=='ppa':self.assertLess(max(r['dividende_mensuel_spa'] for r in rr)-min(r['dividende_mensuel_spa'] for r in rr),1e-8)
    def test_fund(self):
        for r in self.dyn:
            self.assertGreaterEqual(r['stock_fonds'],0)
            self.assertAlmostEqual((r['capacite']+r['reserve_budget']+r['versement_fonds']-max(0,r['ressource_nette']))/1e9,0,places=8)
    def test_no_gain(self):
        fr=next(c for c in self.c if c.code=='FR'); s={'nom':'zero','productivite_ia':0,'perte_heures_max':0}; cfg=json.loads(json.dumps(self.cfg));cfg['physique_france']['prix_mwh']=80
        self.assertTrue(all(r['capacite']==0 for r in trajectory(fr,s,cfg,'test')))
    def test_no_mixed_currency(self):
        rr=[next(r for r in self.rows if r['code']==x) for x in ('FR','US')]
        with self.assertRaises(ValueError):allocate(rr,1,'nominal')
    def test_sensitivity(self):
        ss=sensitivity(self.c,self.cfg); self.assertEqual(len(ss),54);self.assertTrue(all(r['eau_m3']<=r['plafond_eau_m3']+1e-6 for r in ss))
    def test_fr_water(self):
        for r in self.dyn:
            if r['code']=='FR':self.assertLessEqual(r['eau_directe_m3'],self.cfg['physique_france']['eau_directe_m3']+1e-6)
if __name__=='__main__':unittest.main()
