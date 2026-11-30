<script setup lang="ts">
import { Question, TextAnswers } from './schemas';

const props = defineProps<{
    question: Question;
    answers: TextAnswers[];
}>();

function addAnswer() {
    // uuid НЕ задаём: это новый вариант, сервер присвоит ему id при сохранении
    const nextId = props.answers.length > 0
        ? Math.max(...props.answers.map(a => a.id), 0) + 1
        : 1;
    props.answers.push({ id: nextId, questionId: props.question.questionId, text: '' });
}

function removeAnswer(id: number) {
    const idx = props.answers.findIndex(a => a.id === id);
    if (idx >= 0) props.answers.splice(idx, 1);
}
</script>
<style lang="css" src="./style.css" />
<template>
    <div class="question">
        <div class="question-text-container">
            <label for="question-text"> Введите текст вопроса:</label>
            <textarea id="question-text" name="question-text" rows="3" class="question-textarea" v-model="props.question.text"></textarea>
        </div>
        <p class="field-hint">
            Вопрос без оценки: участник выбирает один вариант из списка.
            Пустые варианты при сохранении отбрасываются.
        </p>
        <div class="one-correct-ans-container" v-for="answer in props.answers" :key="answer.id">
            <label for="answer"> Вариант</label>
            <input type="text" name="answer" v-model="answer.text" />
            <button class="remove-ans" type="button" title="Удалить вариант" @click="removeAnswer(answer.id)">×</button>
        </div>
        <button id="add-ans" @click="addAnswer()">добавить вариант</button>
    </div>
</template>
