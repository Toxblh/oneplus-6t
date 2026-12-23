import sys
p=sys.argv[1]; t=open(p).read()
def r(a,b):
    global t
    assert t.count(a)==1,(t.count(a),a); t=t.replace(a,b)
r("""		ports {
			#address-cells = <1>;
			#size-cells = <0>;

			port@0 {
				reg = <0>;
				pmi8998_hs_in: endpoint {
					remote-endpoint = <&usb_1_dwc3_hs>;
				};
			};
""","""		altmodes {
			displayport {
				svid = /bits/ 16 <0xff01>;
				vdo = <0x00001c46>;
			};
		};

		ports {
			#address-cells = <1>;
			#size-cells = <0>;

			port@0 {
				reg = <0>;
				pmi8998_hs_in: endpoint {
					remote-endpoint = <&usb_1_dwc3_hs>;
				};
			};

			port@1 {
				reg = <1>;
				pmi8998_ss_in: endpoint {
					remote-endpoint = <&usb_1_qmpphy_out>;
				};
			};
""")
t+="""
/* experiment: is DisplayPort wired to the connector at all? */
&usb_1_qmpphy {
	vdda-phy-supply = <&vreg_l26a_1p2>;
	vdda-pll-supply = <&vreg_l1a_0p875>;
	mode-switch;
	status = "okay";
};

&usb_1_qmpphy_out {
	remote-endpoint = <&pmi8998_ss_in>;
};

&mdss_dp {
	status = "okay";
};

&mdss_dp_out {
	data-lanes = <0 1>;
};
"""
open(p,"w").write(t)
