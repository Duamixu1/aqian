'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {parseActionCommand,parseSkillCommand,skillSteps,validateSkill}=require('../pet_server/web/app.js');

test('explicit commands match the original demo phrases without substring triggers',()=>{
 for(const [text,name] of [['阿钳，叫醒嗡嗡。','takeoff'],['让嗡嗡转个圈。','spin'],['让它回来休息。','land'],['悬停','hover'],['危险','estop']])assert.equal(parseActionCommand(text),name);
 for(const text of ['不要起飞','他说起飞','如果起飞','向左再起飞','今天心情起飞','我想先聊聊转圈的原理'])assert.equal(parseActionCommand(text),null);
});

test('teaching and invoking use the exact bounded skill grammar',()=>{
 assert.deepEqual(parseSkillCommand('记住动作得意一下：转圈，点头，点头。'),{kind:'save',name:'得意一下',steps:['spin','nod','nod']});
 assert.deepEqual(parseSkillCommand('执行动作得意一下'),{kind:'run',name:'得意一下'});
 assert.deepEqual(skillSteps('向左、点头，悬停'),['left','nod','hover']);
 for(const text of ['不要执行动作得意一下','他说执行动作得意一下','如果执行动作得意一下','记住动作危险：起飞','记住动作危险：降落','记住动作脚本：eval(1)','记住动作很多：'+Array(9).fill('点头').join('，')])assert.equal(parseSkillCommand(text),null);
});

test('saved skill data cannot inject flight toggles or arbitrary code',()=>{
 for(const steps of [['takeoff'],['land'],['estop'],['eval(1)'],[],Array(9).fill('nod')])assert.throws(()=>validateSkill('动作',steps));
 assert.throws(()=>validateSkill('../路径',['hover']));
 assert.throws(()=>validateSkill('<img>',['hover']));
 assert.deepEqual(validateSkill('点头_2',['nod']),{name:'点头_2',steps:['nod']});
});
