// Small interval DTMC for the support matrix.
dtmc

module m
	s : [0..3] init 0;

	[a] s=0 -> [1/4, 3/4] : (s'=1) + [1/4, 3/4] : (s'=2);
	[a] s=1 -> [1/4, 3/4] : (s'=0) + [1/4, 3/4] : (s'=3);
	[a] s=2 -> 1 : (s'=2);
	[a] s=3 -> 1 : (s'=3);
endmodule

label "goal" = s=3;
label "bad" = s=2;

rewards "r"
	s<2 : 1;
endrewards
