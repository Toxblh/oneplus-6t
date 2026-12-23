import sys
p=sys.argv[1]; t=open(p).read()
for a,b in (("	qcom,select-utmi-as-pipe-clk;\n",""),("	maximum-speed = \"high-speed\";\n","	maximum-speed = \"super-speed\";\n"),
 ("	phys = <&usb_1_hsphy>;\n	phy-names = \"usb2-phy\";\n","	phys = <&usb_1_hsphy>, <&usb_1_qmpphy QMP_USB43DP_USB3_PHY>;\n	phy-names = \"usb2-phy\", \"usb3-phy\";\n")):
    assert t.count(a)==1,a; t=t.replace(a,b)
open(p,"w").write(t)
