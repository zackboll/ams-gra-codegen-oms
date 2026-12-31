--  Float32 output for cpp17-charconv-v1 codecs: the shortest binary32 token.
--  The parent's Floating_32 widens to a Long_Float JSON_Value instead.
package AMS_GRA_OMS_JSON_Emitter.Charconv is
   function Floating_32 (Item : Interfaces.IEEE_Float_32) return Value;
end AMS_GRA_OMS_JSON_Emitter.Charconv;
