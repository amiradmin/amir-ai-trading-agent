#property strict
#property description "Read-only M5 candle export. Attach to a separate gold chart."
datetime written=0;
void OnTick()
{
   datetime current=iTime(_Symbol,PERIOD_M5,0);
   if(current<=0 || current==written || MQLInfoInteger(MQL_TESTER)) return;
   MqlRates bars[];
   int n=CopyRates(_Symbol,PERIOD_M5,1,360,bars);
   if(n<48 || bars[n-1].time+300!=current) return;
   long offset=(long)MathRound((double)(TimeCurrent()-TimeGMT())/900.0)*900;
   string name="GoldFeed_"+_Symbol+".csv";
   string tmp=name+".tmp";
   int f=FileOpen(tmp,FILE_WRITE|FILE_CSV|FILE_ANSI,',');
   if(f==INVALID_HANDLE){Print("Export failed ",GetLastError());return;}
   FileWrite(f,"end","open","high","low","close");
   for(int i=0;i<n;i++)
      FileWrite(f,(long)bars[i].time+300-offset,DoubleToString(bars[i].open,_Digits),
        DoubleToString(bars[i].high,_Digits),DoubleToString(bars[i].low,_Digits),DoubleToString(bars[i].close,_Digits));
   FileClose(f);
   if(FileMove(tmp,0,name,FILE_REWRITE)) written=current;
   else Print("File move failed ",GetLastError());
}
