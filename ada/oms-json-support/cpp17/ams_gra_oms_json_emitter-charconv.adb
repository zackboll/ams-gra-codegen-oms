with AMS_GRA_OMS_Float_Conversion;
with AMS_GRA_OMS_JSON_Float32;

package body AMS_GRA_OMS_JSON_Emitter.Charconv is
   package Conversion renames AMS_GRA_OMS_Float_Conversion;
   use type Conversion.Status;

   function Floating_32 (Item : Interfaces.IEEE_Float_32) return Value is
      Text   : Conversion.Token_Buffer;
      Last   : Natural;
      Result : Conversion.Status;
   begin
      AMS_GRA_OMS_JSON_Float32.Require_Platform;
      Conversion.Format (Item, Text, Last, Result);
      if Result /= Conversion.Success then
         raise Program_Error with "Float32 conversion bridge failure";
      end if;
      return (Text => Ada.Strings.Unbounded.To_Unbounded_String (Text (1 .. Last)), others => <>);
   end Floating_32;
end AMS_GRA_OMS_JSON_Emitter.Charconv;
