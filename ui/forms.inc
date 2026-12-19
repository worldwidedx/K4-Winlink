// Native, offline subset of the Winlink Standard Forms library. Variable names
// and viewer names follow the ICS USA templates. Never execute incoming HTML.
struct FormSpec {
    QString id,title,viewer,headline;
    QStringList pages;
    QStringList repeat;
    int limit;
};
static QList<FormSpec> formSpecs(){
    return {
        {"ICS213","ICS 213   General Message","ICS213_Initial_Viewer","subjectline",{
            "inc_name=Incident|to_name=To and position|fm_name=From and position|subjectline=Subject|isexercise=Exercise label",
            "mdate=Date|mtime=Time|message=Message*",
            "approved_name=Approved by|approved_postitle=Position or title"}, {},0},
        {"ICS213RR","ICS 213RR   Resource Request","ICS213RR_Viewer","incname",{
            "incname=Incident|activitydatetime1=Date and time|reqnum=Request number|priority=Priority|reqname=Requestor",
            "delivery=Delivery point|subs1=Substitutions|secapp=Section approval|lognum=Logistics number|supinfo=Supplier details",
            "supname=Supplier|poc=Contact|notes=Notes*",
            "authsig=Authorization|orderby=Ordered by|activitydatetime2=Order date and time|finrepname=Finance name|activitydatetime3=Finance date and time|fincomm=Finance comments"},
            {"qty#=Quantity|kind#=Kind|type#=Type|cost#=Cost|reqdatetime#=Requested by|estdatetime#=Estimated delivery",
             "item#=Item description*"},8},
        {"ICS214","ICS 214   Activity Log","ICS214_Viewer","incident_name",{
            "incident_name=Incident|datetimefrom=Period start|datetimeto=Period end|page=Page",
            "name=Name|ics_position=ICS position|home_agency=Home agency|preparedname=Prepared by"},
            {"activitydatetime#=Date and time|activities#=Activity*"},24},
        {"ICS205","ICS 205   Radio Plan","ICS205 Radio Plan_Viewer","incident_name",{
            "incident_name=Incident|activitydatetime2=Prepared at|datefrom=Start date|timefrom=Start time|dateto=End date|timeto=End time",
            "preparedname=Approved by|activitydatetime1=Approval date and time|iap_page=IAP page|specialinstructions=Special instructions*"},
            {"zonegrp#=Zone or group|ch#=Channel|function#=Function|channelname#=Channel name|assignment#=Assignment|mode#=Mode",
             "rx#=RX frequency|nwmode#=RX narrow or wide|rxtone#=RX tone|tx#=TX frequency|tnwmode#=TX narrow or wide|txtone#=TX tone",
             "remarks#=Channel remarks*"},10},
        {"309","Form 309   Communications Log","Form-309_Viewer","title",{
            "title=Log title|task=Task number|taskname=Task name|activitydatetime1=Date and time|opper=Operational period",
            "opname=Operator|operid=Operator ID|page=Page"},
            {"time#=Time|from#=From|to#=To|sub#=Message subject*"},30},
        {"Reply213","ICS 213   Reply","ICS213_SendReply_Viewer","subjectline",{
            "rply_by=Reply by|rply_position=Position|rply_dtm=Date and time|reply=Reply*"}, {},0}
    };
}
static FormSpec specFor(QString id){
    for(auto spec:formSpecs())if(spec.id==id)return spec;
    return {};
}
static QStringList formPages(FormSpec spec,int rows){
    auto pages=spec.pages;
    for(int n=1;n<=qMin(rows,spec.limit);++n)
        for(auto page:spec.repeat)pages.append(page.replace("#",QString::number(n)));
    return pages;
}
static Obj readForm(Obj file){
    auto name=str(file,"name");
    if(!name.startsWith("RMS_Express_Form_",Qt::CaseInsensitive) ||
       !name.endsWith(".xml",Qt::CaseInsensitive) || fileBytes(file)>131072)return {};
    QXmlStreamReader xml(QByteArray::fromBase64(str(file,"data").toLatin1()));
    QStringList path;
    QString viewer;
    Obj fields;
    while(!xml.atEnd()){
        auto type=xml.readNext();
        if(type==QXmlStreamReader::DTD || type==QXmlStreamReader::EntityReference)return {};
        if(xml.isEndElement()){if(path.isEmpty())return {};path.removeLast();continue;}
        if(!xml.isStartElement())continue;
        auto tag=xml.name().toString().toLower();
        if(path.isEmpty() && tag!="rms_express_form")return {};
        if(path.size()<2){path<<tag;continue;}
        auto value=xml.readElementText();
        if(path.last()=="form_parameters" && tag=="display_form")viewer=value.trimmed();
        if(path.last()=="variables"){
            if(fields.size()>1024 || fields.contains(tag))return {};
            fields[tag]=value;
        }
    }
    if(xml.hasError() || fields.isEmpty())return {};
    for(auto spec:formSpecs())if(!viewer.compare(spec.viewer+".html",Qt::CaseInsensitive))
        return {{"id",spec.id},{"values",fields}};
    return {};
}
static Obj findForm(Obj draft){
    int pos=0;
    for(auto v:draft["files"].toArray()){
        auto parsed=readForm(v.toObject());
        if(!parsed.isEmpty()){parsed["index"]=pos;return parsed;}
        ++pos;
    }
    return {};
}
static QString formType(Obj draft){return str(findForm(draft),"id");}
static QByteArray formXml(FormSpec spec,Obj values,QString call){
    // Only copy fields from the known schema. Incoming forms can include
    // coordinates, instructions and arbitrary extra fields. Never echo them.
    Obj fields;
    bool reply=spec.id=="Reply213";
    auto allowed=formPages(spec,spec.limit);
    if(reply)allowed.append(specFor("ICS213").pages);
    for(auto page:allowed)for(auto item:page.split('|')){
        auto key=item.section('=',0,0);
        if(values.contains(key))fields[key]=str(values,key);
    }
    fields["msgisreply"]=reply?"True":"False";
    fields["msgisforward"]="False";
    fields["msgisacknowledgement"]="False";
    fields["msgseqnum"]="0";
    fields["msgsender"]=call;
    fields["themsgsender"]=reply?str(values,"themsgsender"):call;
    fields["templateversion"]="K4-Pat";
    if(spec.id=="ICS213" || reply)fields["message2"]=str(fields,"message");
    QByteArray bytes;
    QXmlStreamWriter writer(&bytes);
    writer.writeStartDocument();
    writer.writeStartElement("RMS_Express_Form");
    writer.writeStartElement("form_parameters");
    writer.writeTextElement("xml_file_version","1.0");
    writer.writeTextElement("rms_express_version","K4-Pat");
    writer.writeTextElement("submission_datetime",QDateTime::currentDateTimeUtc().toString("yyyyMMddHHmmss"));
    writer.writeTextElement("senders_callsign",call);
    writer.writeTextElement("grid_square","");
    writer.writeTextElement("display_form",spec.viewer+".html");
    writer.writeTextElement("reply_template",spec.id=="ICS213"?"ICS213_SendReply.0":"");
    writer.writeEndElement();
    writer.writeStartElement("variables");
    for(auto key:fields.keys())writer.writeTextElement(key,str(fields,key).trimmed());
    writer.writeEndElement();
    writer.writeEndDocument();
    return writer.hasError()?QByteArray():bytes;
}
static QString renderForm(FormSpec spec,const Obj &values){
    QStringList lines;
    if(spec.id=="Reply213")lines<<renderForm(specFor("ICS213"),values);
    lines<<spec.title.simplified();
    int index=0;
    for(auto page:formPages(spec,spec.limit)){
        int row=index++-spec.pages.size();
        QStringList entries;
        for(auto item:page.split('|')){
            auto v=str(values,item.section('=',0,0)).trimmed();
            if(!v.isEmpty())entries<<item.section('=',1).remove('*')+"   "+v;
        }
        if(entries.isEmpty())continue;
        if(row>=0 && row%spec.repeat.size()==0)lines<<QString("Entry %1").arg(1+row/spec.repeat.size());
        lines<<entries;
    }
    return lines.join("\n");
}
void forms(Obj draft){
    auto existing=findForm(draft);
    start("Standard forms",[=]{compose(draft);});
    label(body,"Use form adds a Winlink XML attachment and a text copy. Review the message before queuing.","dim");
    if(existing.isEmpty() && draft["files"].toArray().size()>=5){
        label(body,"Remove an attachment first. Each form uses one file.","gold");body->addStretch();return;
    }
    for(auto spec:formSpecs()){
        if(!existing.isEmpty() && spec.id!=str(existing,"id"))continue;
        if(existing.isEmpty() && spec.id=="Reply213")continue;
        button(body,(existing.isEmpty()?"":"Edit   ")+spec.title,[=]{
            auto values=existing["values"].toObject();
            if(values.isEmpty()){
                auto now=utc();
                if(spec.id=="ICS213"){
                    values["mdate"]=now.left(10);values["mtime"]=now.mid(11,5)+"Z";
                    values["subjectline"]=str(draft,"subject");
                }else if(spec.id=="ICS205")values["activitydatetime2"]=now+" UTC";
                else if(spec.id=="ICS214")values["datetimefrom"]=now+" UTC";
                else values["activitydatetime1"]=now+" UTC";
                if(spec.id=="309" || spec.id=="ICS214")values["page"]="1";
                if(spec.id=="309")values["operid"]=str(db.state,"call");
            }
            int rows=1;
            for(int n=2;n<=spec.limit;++n)for(auto page:spec.repeat)for(auto item:page.split('|'))
                if(!str(values,item.section('=',0,0).replace("#",QString::number(n))).isEmpty())rows=n;
            formEditor(draft,spec,values,rows,0);
        },"setupTab")->setFixedHeight(54);
    }
    body->addStretch();
}
void reply213(Obj original){
    auto values=findForm(original)["values"].toObject();
    values["rply_dtm"]=utc()+" UTC";
    formEditor(respond(original,false,false),specFor("Reply213"),values,1,0,original);
}
void formEditor(Obj draft,FormSpec spec,Obj values,int rows,int pageIndex,Obj original={}){
    auto cancel=[=]{if(!original.isEmpty())detail(original);else compose(draft);};
    auto pages=formPages(spec,rows);
    auto show=[=](Obj v,int count,int n){formEditor(draft,spec,v,count,n,original);};
    auto backAction=QSharedPointer<Action>::create(cancel);
    start(spec.title,[backAction]{(*backAction)();});
    auto header=line(body);
    auto position=QString("Page %1 of %2").arg(pageIndex+1).arg(pages.size());
    if(pageIndex>=spec.pages.size())position+=QString("    /    Entry %1").arg((pageIndex-spec.pages.size())/spec.repeat.size()+1);
    auto note=label(header,position,"gold",1);
    QList<std::function<void(Obj&)>> read;
    for(auto item:pages[pageIndex].split('|')){
        auto key=item.section('=',0,0),caption=item.section('=',1).remove('*');
        auto r=line(body);
        label(r,caption,"dim")->setFixedWidth(213);
        if(item.endsWith('*')){
            auto area=new QPlainTextEdit(str(values,key));
            area->setObjectName(key);r->addWidget(area,1);
            button(r,"Keys",[=]{composeKeyboard(caption,nullptr,area);});
            read<<[=](Obj &v){v[key]=area->toPlainText().trimmed();};
        }else{
            auto edit=field(r,str(values,key),"");
            edit->setObjectName(key);
            button(r,"Keys",[=]{composeKeyboard(caption,edit);});
            read<<[=](Obj &v){v[key]=edit->text().trimmed();};
        }
    }
    if(!pages[pageIndex].contains('*'))body->addStretch();
    auto snapshot=[=]{auto v=values;for(auto f:read)f(v);return v;};
    if(pageIndex)*backAction=[=]{show(snapshot(),rows,pageIndex-1);};
    auto bar=line(body);
    button(bar,"Cancel",cancel);
    bar->addStretch();
    if(pageIndex+1<pages.size()){
        button(bar,"Next",[=]{show(snapshot(),rows,pageIndex+1);},"primary");return;
    }
    if(rows<spec.limit)button(bar,"Add entry",[=]{show(snapshot(),rows+1,pageIndex+1);});
    button(bar,"Use form",[=]{
        auto v=snapshot();
        if(str(v,spec.headline).isEmpty() && spec.id!="Reply213"){
            note->setText("Enter the "+spec.pages.first().section(spec.headline+"=",1).section('|',0,0).toLower()+" on page 1.");return;
        }
        if((spec.id=="ICS213" && str(v,"message").isEmpty()) || (spec.id=="Reply213" && str(v,"reply").isEmpty())){
            note->setText(spec.id=="ICS213"?"Enter a message on page 2.":"Enter a reply.");return;
        }
        Obj output=draft;
        auto existing=findForm(draft);
        QString bodyText=str(draft,"body");
        QString subject=str(draft,"subject");
        if(!existing.isEmpty()){
            auto previous=existing["values"].toObject();
            auto old=renderForm(spec,previous);
            int offset=bodyText.lastIndexOf(old);
            if(offset<0){
                note->setText("The text copy changed. Remove the old form in Files before creating a replacement.");return;
            }
            bodyText.remove(offset,old.size());
            if(subject==spec.id+" - "+str(previous,spec.headline))subject.clear();
        }
        if(subject.isEmpty())subject=spec.id+" - "+str(v,spec.headline);
        output["subject"]=subject.simplified();
        auto copy=renderForm(spec,v);
        QString sig=signatureText();
        if(!sig.isEmpty() && bodyText.trimmed()==sig)bodyText=copy+"\n\n"+sig;
        else bodyText=bodyText.trimmed().isEmpty()?copy:bodyText.trimmed()+"\n\n"+copy;
        output["body"]=bodyText;
        auto xml=formXml(spec,v,str(db.state,"call"));
        if(xml.isEmpty() || xml.size()>131072){note->setText("Unable to encode form. Check the fields and size.");return;}
        auto files=draft["files"].toArray();
        Obj file{{"name","RMS_Express_Form_"+spec.viewer+".xml"},{"data",QString::fromLatin1(xml.toBase64())}};
        if(existing.isEmpty())files.append(file);else files[existing["index"].toInt()]=file;
        output["files"]=files;
        compose(output);
    },"primary");
}

