with Ada.Unchecked_Conversion;
with Interfaces.C;
with System;

package body AMS_GRA_OMS_Float_Conversion is
   use Interfaces;
   use type Interfaces.C.size_t;

   pragma Compile_Time_Error
     (Float32'Size /= 32 or else Float32'Machine_Radix /= 2
      or else Float32'Machine_Mantissa /= 24 or else Float32'Machine_Emin /= -125
      or else Float32'Machine_Emax /= 128,
      "IEEE_Float_32 is not IEEE binary32");
   pragma Compile_Time_Error
     (Float64'Size /= 64 or else Float64'Machine_Radix /= 2
      or else Float64'Machine_Mantissa /= 53 or else Float64'Machine_Emin /= -1021
      or else Float64'Machine_Emax /= 1024,
      "IEEE_Float_64 is not IEEE binary64");

   function To_Bits is new Ada.Unchecked_Conversion (Float32, Unsigned_32);
   function To_Bits is new Ada.Unchecked_Conversion (Float64, Unsigned_64);
   function From_Bits is new Ada.Unchecked_Conversion (Unsigned_32, Float32);
   function From_Bits is new Ada.Unchecked_Conversion (Unsigned_64, Float64);

   function C_Environment return C.int
     with Import, Convention => C, External_Name => "ams_gra_oms_charconv_environment";
   function C_Parse_32
     (Text : System.Address; Length : C.size_t; Bits : access Unsigned_32) return C.int
     with Import, Convention => C, External_Name => "ams_gra_oms_charconv_parse_f32";
   function C_Parse_64
     (Text : System.Address; Length : C.size_t; Bits : access Unsigned_64) return C.int
     with Import, Convention => C, External_Name => "ams_gra_oms_charconv_parse_f64";
   function C_Special_32
     (Text : System.Address; Length : C.size_t; Bits : access Unsigned_32) return C.int
     with Import, Convention => C, External_Name => "ams_gra_oms_charconv_special_f32";
   function C_Special_64
     (Text : System.Address; Length : C.size_t; Bits : access Unsigned_64) return C.int
     with Import, Convention => C, External_Name => "ams_gra_oms_charconv_special_f64";
   function C_Format_32
     (Bits : Unsigned_32; Text : System.Address; Capacity : C.size_t;
      Length : access C.size_t) return C.int
     with Import, Convention => C, External_Name => "ams_gra_oms_charconv_format_f32";
   function C_Format_64
     (Bits : Unsigned_64; Text : System.Address; Capacity : C.size_t;
      Length : access C.size_t) return C.int
     with Import, Convention => C, External_Name => "ams_gra_oms_charconv_format_f64";

   function To_Status (Code : C.int) return Status is
     (case Code is
         when 0      => Success,
         when 1      => Unsupported_Environment,
         when 2      => Invalid_Token,
         when 3      => Overflow,
         when others => Internal_Failure);

   function Environment return Status is (To_Status (C_Environment));

   --  An empty String has no byte whose address could be passed.
   function Empty_Token return Status is
     (if Environment = Success then Invalid_Token else Environment);

   generic
      type Float_Type is private;
      type Bits_Type is mod <>;
      with function From_Bits (Bits : Bits_Type) return Float_Type;
      with function Convert
        (Text : System.Address; Length : C.size_t; Bits : access Bits_Type) return C.int;
   procedure Read (Text : String; Value : out Float_Type; Result : out Status);

   procedure Read (Text : String; Value : out Float_Type; Result : out Status) is
      Bits : aliased Bits_Type := 0;
   begin
      Result :=
        (if Text'Length = 0 then Empty_Token
         else To_Status (Convert (Text'Address, Text'Length, Bits'Access)));
      Value := From_Bits (if Result = Success then Bits else 0);
   end Read;

   procedure Read_32 is new Read (Float32, Unsigned_32, From_Bits, C_Parse_32);
   procedure Read_64 is new Read (Float64, Unsigned_64, From_Bits, C_Parse_64);
   procedure Read_Special_32 is new Read (Float32, Unsigned_32, From_Bits, C_Special_32);
   procedure Read_Special_64 is new Read (Float64, Unsigned_64, From_Bits, C_Special_64);

   procedure Parse (Token : String; Value : out Float32; Result : out Status)
     renames Read_32;
   procedure Parse (Token : String; Value : out Float64; Result : out Status)
     renames Read_64;
   procedure Parse_Special (Text : String; Value : out Float32; Result : out Status)
     renames Read_Special_32;
   procedure Parse_Special (Text : String; Value : out Float64; Result : out Status)
     renames Read_Special_64;

   procedure Finish
     (Code : C.int; Length : C.size_t; Last : out Natural; Result : out Status) is
   begin
      Result := To_Status (Code);
      if Result = Success and then Length not in 1 .. Token_Buffer'Length then
         Result := Internal_Failure;
      end if;
      Last := (if Result = Success then Natural (Length) else 0);
   end Finish;

   procedure Format
     (Value : Float32; Text : out Token_Buffer; Last : out Natural; Result : out Status)
   is
      Length : aliased C.size_t := 0;
      Code   : C.int;
   begin
      Text := (others => ' ');
      Code := C_Format_32 (To_Bits (Value), Text'Address, Text'Length, Length'Access);
      Finish (Code, Length, Last, Result);
   end Format;

   procedure Format
     (Value : Float64; Text : out Token_Buffer; Last : out Natural; Result : out Status)
   is
      Length : aliased C.size_t := 0;
      Code   : C.int;
   begin
      Text := (others => ' ');
      Code := C_Format_64 (To_Bits (Value), Text'Address, Text'Length, Length'Access);
      Finish (Code, Length, Last, Result);
   end Format;
end AMS_GRA_OMS_Float_Conversion;
