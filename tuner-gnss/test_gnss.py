import unittest
from gnss import C, SV, solve, observe, struct, dist, sin, cos

class TestFix(unittest.TestCase):
    def test_without_gps(self):
        observations = {}
        orbits = {}
        for system, first in [(2,301), (1,1)]:
            data = b'\x05'
            for sv, sat in enumerate([(21000000,15000000,0),(21000000,-15000000,0),
                                      (17000000,0,20000000),(17000000,0,-20000000),
                                      (26500000,0,0)],first):
                delay = dist(sat,(6378137,0,0))/C
                angle = 7.292115e-5*delay
                x,y,z = sat
                tx = 300000-delay*1000 + (5 if system == 1 else 0)
                orbits[sv] = {2:struct.pack('<d',300.),16:struct.pack('<3d',
                    x*cos(angle)-y*sin(angle),x*sin(angle)+y*cos(angle),z),
                    17:bytes(72),18:bytes(16)}
                data += SV.pack(sv,0,0,1,1,0,5,5,350,0,0,int(tx),tx%1,*([0]*13))
            report = {3:bytes([system]),24:struct.pack('<IHIff',system,0,300000,0,0),27:data}
            observe(report,8,orbits,observations)
        self.assertEqual(len(observations),5)
        self.assertEqual(set(k[0] for k in observations),{2})
        lat,lon = solve(observations)
        self.assertAlmostEqual(lat,0,5)
        self.assertAlmostEqual(lon,0,5)
        self.assertIsNone(solve(dict(list(observations.items())[:3])))
