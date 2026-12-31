--  cpp17-charconv-v1 body of the existing AMS_GRA_OMS_JSON_Float32 spec. The
--  number grammar, the conversion and the environment check are all behind
--  AMS_GRA_OMS_Float_Conversion.
with AMS_GRA_OMS_Float_Conversion;

package body AMS_GRA_OMS_JSON_Float32 is
   package Conversion renames AMS_GRA_OMS_Float_Conversion;
   use type Float32;

   procedure Check (Result : Conversion.Status) is
   begin
      case Result is
         when Conversion.Success => null;
         when Conversion.Unsupported_Environment =>
            raise Unsupported_Platform with
              "cpp17-charconv-v1 requires Linux x86-64 or AArch64, round-to-nearest and gradual underflow";
         when Conversion.Invalid_Token =>
            raise Validation_Error with "invalid Float32 token";
         when Conversion.Overflow =>
            raise Validation_Error with "Float32 overflow";
         when Conversion.Internal_Failure =>
            raise Program_Error with "Float32 conversion bridge failure";
      end case;
   end Check;

   procedure Require_Platform is
   begin
      Check (Conversion.Environment);
   end Require_Platform;

   function Number (Token : String) return Float32 is
      Value  : Float32;
      Result : Conversion.Status;
   begin
      Conversion.Parse (Token, Value, Result);
      Check (Result);
      return Value;
   end Number;

   function Special (Text : String) return Float32 is
      Value  : Float32;
      Result : Conversion.Status;
   begin
      Conversion.Parse_Special (Text, Value, Result);
      Check (Result);
      return Value;
   end Special;

   --  Required by the shared spec. Codecs of this profile do not use it: they
   --  write AMS_GRA_OMS_JSON_Emitter.Charconv.Floating_32 tokens, because a
   --  JSON_Value can only hold a Long_Float.
   function Encode (Value : Float32) return GNATCOLL.JSON.JSON_Value is
   begin
      Require_Platform;
      if Value /= Value then
         return GNATCOLL.JSON.Create ("NaN");
      elsif Value > Float32'Last then
         return GNATCOLL.JSON.Create ("Infinity");
      elsif Value < -Float32'Last then
         return GNATCOLL.JSON.Create ("-Infinity");
      end if;
      return GNATCOLL.JSON.Create (Long_Float (Value));
   end Encode;
end AMS_GRA_OMS_JSON_Float32;
