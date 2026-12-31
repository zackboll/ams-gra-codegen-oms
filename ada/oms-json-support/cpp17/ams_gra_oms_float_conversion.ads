with Interfaces;

--  Private numerical conversion layer of the cpp17-charconv-v1 runtime.
--
--  This is the only Ada unit that knows a foreign language is involved: the
--  body imports the C ABI in ams_gra_oms_charconv_bridge.h. A native Ada
--  implementation replaces the body and nothing else. Generated code never
--  names this package.
package AMS_GRA_OMS_Float_Conversion is
   subtype Float32 is Interfaces.IEEE_Float_32;
   subtype Float64 is Interfaces.IEEE_Float_64;

   type Status is
     (Success,
      Unsupported_Environment,  --  target or floating-point control state
      Invalid_Token,            --  not one RFC 8259 number / OMS special
      Overflow,                 --  rounds to an infinity
      Internal_Failure);        --  bridge contract or toolchain defect

   --  The longest token is 25 characters, including any quotes.
   subtype Token_Buffer is String (1 .. 32);

   function Environment return Status;

   --  Convert exactly one JSON number. Value is meaningful only on Success.
   procedure Parse (Token : String; Value : out Float32; Result : out Status);
   procedure Parse (Token : String; Value : out Float64; Result : out Status);

   --  Convert the decoded text NaN, Infinity or -Infinity.
   procedure Parse_Special (Text : String; Value : out Float32; Result : out Status);
   procedure Parse_Special (Text : String; Value : out Float64; Result : out Status);

   --  Text (1 .. Last) is a complete JSON token: the shortest number that
   --  converts back to Value, or a quoted special string.
   procedure Format
     (Value : Float32; Text : out Token_Buffer; Last : out Natural; Result : out Status);
   procedure Format
     (Value : Float64; Text : out Token_Buffer; Last : out Natural; Result : out Status);
end AMS_GRA_OMS_Float_Conversion;
