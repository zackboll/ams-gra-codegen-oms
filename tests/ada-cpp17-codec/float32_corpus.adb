--  ADA-OMS-CODEC-001: Float32 corpora through the generated FloatPayload codec
--  (tests/fixtures/service-generate/codec-ada-float32.xsd).
--
--    float32_corpus decode TSV   rows EXPECTED_BITS|OVERFLOW <TAB> TOKEN
--    float32_corpus encode TSV   rows BITS <TAB> EXPECTED_TOKEN
--
--  The value is placed in a direct, a named and a repeated Float32 member.
with Ada.Command_Line;
with Ada.Strings.Fixed;
with Ada.Text_IO; use Ada.Text_IO;
with Ada.Unchecked_Conversion;
with Interfaces;
with Programs.Oam;
with Service_Codec;
procedure Float32_Corpus is
   package Model renames Programs.Oam;
   use type Interfaces.Unsigned_32;
   subtype F32 is Interfaces.IEEE_Float_32;
   function To_Bits is new Ada.Unchecked_Conversion (F32, Interfaces.Unsigned_32);
   function From_Bits is new Ada.Unchecked_Conversion (Interfaces.Unsigned_32, F32);

   function Document (Token : String) return String is
     ("{""Required"":" & Token & ",""Named"":" & Token
      & ",""Closed"":0,""Open"":1,""Lower"":0,""Bounded"":[" & Token
      & "],""Unbounded"":[0,0],""NamedRepeated"":[0],""Nested"":{""Value"":" & Token
      & "},""Choice"":{""Integer"":1},""Count"":1,""Enabled"":true,"
      & """Observed"":""2026-10-17T01:02:03Z"",""Elapsed"":""PT1.5S""}");

   Decoding : constant Boolean := Ada.Command_Line.Argument (1) = "decode";
   Item     : Model.FloatPayload := Service_Codec.Decode_FloatPayload (Document ("0"));
   Input    : File_Type;
   Rows, Overflow : Natural := 0;
begin
   Open (Input, In_File, Ada.Command_Line.Argument (2));
   while not End_Of_File (Input) loop
      declare
         Line  : constant String := Get_Line (Input);
         Tab   : constant Positive := Ada.Strings.Fixed.Index (Line, (1 => ASCII.HT));
         First : constant String := Line (Line'First .. Tab - 1);
         Token : constant String := Line (Tab + 1 .. Line'Last);
      begin
         Rows := Rows + 1;
         if not Decoding then
            declare
               Value : constant F32 := From_Bits (Interfaces.Unsigned_32'Value ("16#" & First & "#"));
            begin
               Item.Required := Value;
               Item.Named := Model.Unconstrained (Value);
               Item.Bounded := Model.To_Sequence ((1 => Value));
               Item.Nested.Value := Value;
               if Service_Codec.Encode_FloatPayload (Item) /= Document (Token) then
                  raise Program_Error with "encode mismatch: " & First;
               end if;
            end;
         elsif First = "OVERFLOW" then
            begin
               Item := Service_Codec.Decode_FloatPayload (Document (Token));
               raise Program_Error with "overflow accepted: " & Token;
            exception
               when Service_Codec.Codec_Error => Overflow := Overflow + 1;
            end;
         else
            declare
               Expected : constant Interfaces.Unsigned_32 := Interfaces.Unsigned_32'Value ("16#" & First & "#");
            begin
               Item := Service_Codec.Decode_FloatPayload (Document (Token));
               if To_Bits (Item.Required) /= Expected
                 or else To_Bits (F32 (Item.Named)) /= Expected
                 or else To_Bits (Model.Element (Item.Bounded, 1)) /= Expected
                 or else To_Bits (Item.Nested.Value) /= Expected
               then
                  raise Program_Error with "decode mismatch: " & Token;
               end if;
            end;
         end if;
      end;
   end loop;
   Close (Input);
   Put_Line ("ADA_OMS_CODEC_001_FLOAT32 mode=" & Ada.Command_Line.Argument (1)
             & " rows=" & Rows'Image & " overflow=" & Overflow'Image);
end Float32_Corpus;
