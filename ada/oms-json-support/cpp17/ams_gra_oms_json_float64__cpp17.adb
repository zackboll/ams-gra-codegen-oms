--  cpp17-charconv-v1 body of the existing AMS_GRA_OMS_JSON_Float64 spec. The
--  number grammar, the conversion and the environment check are all behind
--  AMS_GRA_OMS_Float_Conversion.
with AMS_GRA_OMS_Float_Conversion;

package body AMS_GRA_OMS_JSON_Float64 is
   package Conversion renames AMS_GRA_OMS_Float_Conversion;

   procedure Check (Result : Conversion.Status) is
   begin
      case Result is
         when Conversion.Success => null;
         when Conversion.Unsupported_Environment =>
            raise Unsupported_Platform with
              "cpp17-charconv-v1 requires Linux x86-64 or AArch64, round-to-nearest and gradual underflow";
         when Conversion.Invalid_Token =>
            raise Validation_Error with "invalid Float64 token";
         when Conversion.Overflow =>
            raise Validation_Error with "Float64 overflow";
         when Conversion.Internal_Failure =>
            raise Program_Error with "Float64 conversion bridge failure";
      end case;
   end Check;

   procedure Require_Platform is
   begin
      Check (Conversion.Environment);
   end Require_Platform;

   function Number (Token : String) return Float64 is
      Value  : Float64;
      Result : Conversion.Status;
   begin
      Conversion.Parse (Token, Value, Result);
      Check (Result);
      return Value;
   end Number;

   function Special (Text : String) return Float64 is
      Value  : Float64;
      Result : Conversion.Status;
   begin
      Conversion.Parse_Special (Text, Value, Result);
      Check (Result);
      return Value;
   end Special;

   function Token (Value : Float64) return String is
      Text   : Conversion.Token_Buffer;
      Last   : Natural;
      Result : Conversion.Status;
   begin
      Conversion.Format (Value, Text, Last, Result);
      Check (Result);
      return Text (1 .. Last);
   end Token;
end AMS_GRA_OMS_JSON_Float64;
