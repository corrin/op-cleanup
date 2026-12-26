import test from "node:test";
import assert from "node:assert/strict";
import {destination, issue, order, reasons} from "./rotation/model.js";
const site = {url:"https://example.com/login"};
test("manual links preserve the saved address",()=>{
  assert.equal(destination(site,{}),site.url);
  const legacy={url:"http://box.example.com:8080/app/signin?next=home#start",domain:"example.com",subdomains:true};
  assert.equal(destination(legacy,{}),legacy.url);
  assert.equal(matchingSite({sites:[legacy]},"box.example.com:8080"),legacy);
  assert.equal(matchingSite({sites:[legacy]},"other.example.com:8080"),legacy);
  assert.equal(matchingSite({sites:[legacy]},"box.example.com:8081"),undefined);
});
test("report boundaries",()=>{
  assert.throws(()=>issue("127.0.0.1",reasons[0],"1"));
  assert.throws(()=>issue("example.com","private","1"));
});
test("modified date order",()=>{
  const data = [{modified:"2025",title:"A"},{modified:"2020",title:"B"}];
  assert.equal(order(data,"old")[0].title,"B");
  assert.equal(order(data,"new")[0].title,"A");
});
import {makeDirectory, matchingSite, webHost, related} from "./rotation/model.js";
import {readFileSync} from "node:fs";
const lookup=makeDirectory(JSON.parse(readFileSync("rotation/sites.json","utf8")));
test("Adobe service hosts route to account security without trusting lookalikes",()=>{
  const saved={url:"https://adobeid-na1.services.adobe.com/",domain:"adobe.com"};
  const item={title:"Adobe",sites:[saved]};
  assert.equal(matchingSite(item,"www.adobe.com"),undefined);
  saved.subdomains=true;
  assert.equal(matchingSite(item,"www.adobe.com"),saved);
  assert.equal(destination(saved,lookup(webHost(saved.url),saved.domain)),"https://account.adobe.com/security");
  for(const host of ["adobe.com.evil.example","notadobe.com",""])
    assert.equal(matchingSite(item,host,lookup),undefined);
  assert.equal(webHost("http://www.adobe.com"),"www.adobe.com");
  assert.equal(webHost("https://www.adobe.com:444/"),"www.adobe.com:444");
  assert.ok(related(item,{sites:[{url:"https://www.adobe.com/",domain:"adobe.com"}]}));
  assert.ok(!related(item,{title:"Adobe",sites:[{url:"https://other.example/"}]}));
});
test("current site leads without disturbing sort order",()=>{
  const list=["Adobe","Reddit","Zebra"].map((title,n)=>({title,key:title,modified:String(2020+n),
    sites:[{url:"https://"+title.toLowerCase()+".com/",domain:title.toLowerCase()+".com",subdomains:true}]}));
  assert.deepEqual(order(list,"new","www.reddit.com").map(i=>i.title),["Reddit","Zebra","Adobe"]);
  assert.deepEqual(order(list,"old","www.reddit.com").map(i=>i.title),["Reddit","Adobe","Zebra"]);
  assert.deepEqual(list.map(i=>i.title),["Adobe","Reddit","Zebra"]);
  list[1].archived=true;
  assert.equal(order(list,"old","www.reddit.com")[0].title,"Reddit");
  assert.equal(order(list,"old").length,2);
  assert.equal(order(list,"old")[0].title,"Adobe");
});
