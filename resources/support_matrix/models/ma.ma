// Small Markov automaton for the support matrix. The parameter p is instantiated for non-parametric value types.
ma

const double p;

module m
	s : [0..3] init 0;

	[a] s=0 -> p : (s'=1) + (1-p) : (s'=2);
	[b] s=0 -> 1/4 : (s'=1) + 3/4 : (s'=2);
	<> s=1 -> 1 : (s'=0) + 1 : (s'=3);
	<> s=2 -> 1 : (s'=2);
	<> s=3 -> 1 : (s'=3);
endmodule

label "goal" = s=3;
label "bad" = s=2;

rewards "r"
	s<2 : 1;
endrewards
