#property strict
#property description "Export closed XAUUSD_l M5 bid bars in broker time. No orders."
void OnStart()
{
   if(_Symbol!="XAUUSD_l" || MQLInfoInteger(MQL_TESTER) || !TerminalInfoInteger(TERMINAL_CONNECTED))
   { Print("Open a connected XAUUSD_l chart."); return; }
   MqlRates bars[];
   datetime end=TimeCurrent();
   datetime start=end-731*86400;
   int count=CopyRates(_Symbol,PERIOD_M5,start,end,bars);
   if(count<1000 || bars[0].time>start+7*86400 || bars[count-1].time<end-7*86400)
   { Print("Need two years of M5 history. Set Max bars in chart to 500000, restart, load M5 and retry. Bars ",count); return; }
   string file="GoldResearch.csv",tmp="GoldResearch.part";
   int f=FileOpen(tmp,FILE_WRITE|FILE_CSV|FILE_ANSI,',',CP_UTF8);
   if(f==INVALID_HANDLE){Print("Cannot create research export.");return;}
   bool ok=FileWrite(f,"broker_time","open","high","low","close")>0;
   int written=0;
   for(int i=0;i<count && ok;i++)
   {
      if(IsStopped()){ok=false;break;}
      if(bars[i].time+300>end)continue;
      ok=FileWrite(f,TimeToString(bars[i].time,TIME_DATE|TIME_MINUTES),DoubleToString(bars[i].open,_Digits),
        DoubleToString(bars[i].high,_Digits),DoubleToString(bars[i].low,_Digits),DoubleToString(bars[i].close,_Digits))>0;
      if(ok)written++;
   }
   FileClose(f);
   if(!ok || !FileMove(tmp,0,file,FILE_REWRITE)){Print("Export failed. Do not use previous CSV.");return;}
   Print("Saved MQL5/Files/GoldResearch.csv. Closed M5 bars ",written);
}
