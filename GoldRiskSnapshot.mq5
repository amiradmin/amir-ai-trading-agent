#property strict
#property script_show_inputs
#property description "Read-only XAUUSD_l minimum-volume study. Writes private values to MQL5/Files/GoldRiskSnapshot.json."
string Num(double v){return DoubleToString(v,8);}
void OnStart()
{
   if(FileIsExist("GoldRiskSnapshot.json") && !FileDelete("GoldRiskSnapshot.json")){Print("Cannot clear previous snapshot");return;}
   if(_Symbol!="XAUUSD_l" || !TerminalInfoInteger(TERMINAL_CONNECTED) || MQLInfoInteger(MQL_TESTER))
   { Print("Use a connected XAUUSD_l chart."); return; }
   MqlTick q;
   double vol=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MIN);
   double tick=SymbolInfoDouble(_Symbol,SYMBOL_TRADE_TICK_SIZE);
   if(!SymbolInfoTick(_Symbol,q) || q.ask<q.bid || q.bid<=10 || vol<=0 || tick<=0 || MathAbs((double)(TimeTradeServer()-q.time))>60)
   { Print("Quote stale or specifications unavailable.");return; }
   string currency=AccountInfoString(ACCOUNT_CURRENCY);
   StringReplace(currency,"¢","CENT");
   string json="{\"symbol\":\"XAUUSD_l\",\"currency\":\""+currency+"\",\"utc\":"+IntegerToString((long)TimeGMT())
      +",\"balance\":"+Num(AccountInfoDouble(ACCOUNT_BALANCE))+",\"equity\":"+Num(AccountInfoDouble(ACCOUNT_EQUITY))
      +",\"free\":"+Num(AccountInfoDouble(ACCOUNT_MARGIN_FREE))+",\"vol\":"+Num(vol)
      +",\"bid\":"+Num(q.bid)+",\"ask\":"+Num(q.ask)
      +",\"minimum\":"+Num(SymbolInfoInteger(_Symbol,SYMBOL_TRADE_STOPS_LEVEL)*_Point)+",\"rows\":[";
   int distances[]={1,2,3,5,7,10};
   for(int i=0;i<2;i++)
   {
      ENUM_ORDER_TYPE side=(i==0?ORDER_TYPE_BUY:ORDER_TYPE_SELL);
      string label=(i==0?"BUY":"SELL");
      double entry=(i==0?q.ask:q.bid),other=(i==0?q.bid:q.ask),margin,spread;
      if(!OrderCalcMargin(side,_Symbol,vol,entry,margin) || !OrderCalcProfit(side,_Symbol,vol,entry,other,spread))
      {Print("Margin or spread calculation failed ",GetLastError());return;}
      for(int j=0;j<ArraySize(distances);j++)
      {
         double move=MathCeil(distances[j]/tick)*tick,profit;
         double target=NormalizeDouble(other+(i==0?-move:move),_Digits);
         if(!OrderCalcProfit(side,_Symbol,vol,entry,target,profit))
         {Print("Loss calculation failed ",GetLastError());return;}
         if(i+j>0)json+=",";
         json+="[\""+label+"\","+Num(move)+","+Num(-profit)+","+Num(margin)+","+Num(-spread)+"]";
      }
   }
   int f=FileOpen("GoldRiskSnapshot.json",FILE_WRITE|FILE_TXT|FILE_ANSI,0,CP_UTF8);
   if(f==INVALID_HANDLE){Print("Snapshot file unavailable");return;}
   FileWriteString(f,json+"]}");
   FileClose(f);
   Print("GoldRiskSnapshot.json saved. Run the local analyzer within five minutes.");
}
